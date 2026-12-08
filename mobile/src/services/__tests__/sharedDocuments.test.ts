import { Platform } from 'react-native';
import * as FileSystem from 'expo-file-system/legacy';
import * as IntentLauncher from 'expo-intent-launcher';
import * as Sharing from 'expo-sharing';
import axios from 'axios';
import { authGet } from '../apiClient';
import { getStoredJwt } from '../auth';
import { getSimulateHeaders } from '../simulateRole';
import {
  downloadSharedDocument,
  listSharedDocuments,
  openSharedDocument,
  SharedDocumentsSessionExpiredError,
  type SharedDocument,
} from '../sharedDocuments';

jest.mock('react-native', () => ({ Platform: { OS: 'ios' } }), { virtual: true });
jest.mock('expo-file-system/legacy', () => ({
  cacheDirectory: 'file://cache/',
  downloadAsync: jest.fn(),
  deleteAsync: jest.fn(),
  getContentUriAsync: jest.fn(),
}), { virtual: true });
jest.mock('expo-intent-launcher', () => ({ startActivityAsync: jest.fn() }), { virtual: true });
jest.mock('expo-sharing', () => ({ isAvailableAsync: jest.fn(), shareAsync: jest.fn() }), { virtual: true });
jest.mock('axios', () => ({ __esModule: true, default: { get: jest.fn() } }));
jest.mock('../apiClient', () => ({ authGet: jest.fn() }));
jest.mock('../auth', () => ({ getStoredJwt: jest.fn() }));
jest.mock('../simulateRole', () => ({ getSimulateHeaders: jest.fn() }));

const document: SharedDocument = {
  id: 'shared-1',
  filename: 'safety.pdf',
  shared_permission: 'view',
};

beforeEach(() => {
  jest.clearAllMocks();
  Platform.OS = 'ios';
  (getStoredJwt as jest.Mock).mockResolvedValue('jwt-token');
  (getSimulateHeaders as jest.Mock).mockResolvedValue({ 'X-Simulate-Role': 'paneltec_civil' });
  (FileSystem.downloadAsync as jest.Mock).mockResolvedValue({
    status: 200,
    headers: { 'content-type': 'application/pdf' },
  });
  (FileSystem.deleteAsync as jest.Mock).mockResolvedValue(undefined);
  (FileSystem.getContentUriAsync as jest.Mock).mockResolvedValue('content://shared-1');
  (Sharing.isAvailableAsync as jest.Mock).mockResolvedValue(true);
  (Sharing.shareAsync as jest.Mock).mockResolvedValue(undefined);
  (IntentLauncher.startActivityAsync as jest.Mock).mockResolvedValue(undefined);
});

it('declares the mobile platform when listing shared documents', async () => {
  (authGet as jest.Mock).mockResolvedValue({ ok: true, data: [] });

  await expect(listSharedDocuments()).resolves.toEqual([]);

  expect(authGet).toHaveBeenCalledWith('/api/document-library/shared-with-me', { clientPlatform: 'mobile' });
});

it('explains when the user lacks permission to view shared documents', async () => {
  (authGet as jest.Mock).mockResolvedValue({ ok: false, error: 'HTTP 403', status: 403 });

  await expect(listSharedDocuments()).rejects.toThrow('You do not have permission to view shared documents.');
});

it('includes platform and simulated-role headers when downloading a shared file', async () => {
  await downloadSharedDocument({ ...document, shared_permission: 'download' });

  expect(FileSystem.downloadAsync).toHaveBeenCalledWith(
    expect.stringContaining('/files/shared-1/download'),
    expect.stringContaining('safety.pdf'),
    {
      headers: {
        Authorization: 'Bearer jwt-token',
        'X-Client-Platform': 'mobile',
        'X-Simulate-Role': 'paneltec_civil',
      },
    },
  );
});

it('does not request a download for a view-only share', async () => {
  await expect(downloadSharedDocument(document)).rejects.toThrow('view only');
  expect(FileSystem.downloadAsync).not.toHaveBeenCalled();
});

describe('openSharedDocument', () => {
  it('fetches with the stored JWT and opens the iOS document preview', async () => {
    await openSharedDocument(document);

    expect(FileSystem.downloadAsync).toHaveBeenCalledWith(
      expect.stringContaining('/files/shared-1/open'),
      expect.stringContaining('safety.pdf'),
      {
        headers: {
          Authorization: 'Bearer jwt-token',
          'X-Client-Platform': 'mobile',
          'X-Simulate-Role': 'paneltec_civil',
        },
      },
    );
    expect(Sharing.shareAsync).toHaveBeenCalledWith(
      expect.stringContaining('safety.pdf'),
      expect.objectContaining({ mimeType: 'application/pdf', UTI: 'com.adobe.pdf' }),
    );
    expect(FileSystem.deleteAsync).toHaveBeenCalledWith(expect.any(String), { idempotent: true });
  });

  it('opens the downloaded file with an Android viewer', async () => {
    Platform.OS = 'android';

    await openSharedDocument(document);

    expect(IntentLauncher.startActivityAsync).toHaveBeenCalledWith('android.intent.action.VIEW', {
      data: 'content://shared-1',
      flags: 1,
      type: 'application/pdf',
    });
    expect(FileSystem.deleteAsync).toHaveBeenCalledWith(expect.any(String), { idempotent: true });
  });

  it('opens an authenticated browser preview in a new tab', async () => {
    Platform.OS = 'web';
    const popup = {
      opener: {},
      location: { href: '' },
      close: jest.fn(),
    } as unknown as Window;
    const originalWindow = Object.getOwnPropertyDescriptor(globalThis, 'window');
    const originalCreateObjectURL = Object.getOwnPropertyDescriptor(URL, 'createObjectURL');
    const originalRevokeObjectURL = Object.getOwnPropertyDescriptor(URL, 'revokeObjectURL');
    const openWindow = jest.fn(() => popup);
    const createObjectURL = jest.fn(() => 'blob:shared-document');
    Object.defineProperty(globalThis, 'window', {
      configurable: true,
      value: { open: openWindow },
    });
    Object.defineProperty(URL, 'createObjectURL', { configurable: true, value: createObjectURL });
    Object.defineProperty(URL, 'revokeObjectURL', { configurable: true, value: jest.fn() });
    (axios.get as jest.Mock).mockResolvedValue({
      data: new Blob(['document bytes']),
      headers: { 'content-type': 'application/pdf' },
    });
    jest.useFakeTimers();

    try {
      await openSharedDocument(document);

      expect(openWindow).toHaveBeenCalledWith('about:blank', '_blank');
      expect(axios.get).toHaveBeenCalledWith(
        expect.stringContaining('/files/shared-1/open'),
        expect.objectContaining({
          headers: {
            Authorization: 'Bearer jwt-token',
            'X-Client-Platform': 'mobile',
            'X-Simulate-Role': 'paneltec_civil',
          },
          responseType: 'blob',
        }),
      );
      expect(createObjectURL).toHaveBeenCalledWith(expect.any(Blob));
      expect(popup.location.href).toBe('blob:shared-document');
    } finally {
      jest.useRealTimers();
      if (originalWindow) Object.defineProperty(globalThis, 'window', originalWindow);
      else Reflect.deleteProperty(globalThis, 'window');
      if (originalCreateObjectURL) Object.defineProperty(URL, 'createObjectURL', originalCreateObjectURL);
      else Reflect.deleteProperty(URL, 'createObjectURL');
      if (originalRevokeObjectURL) Object.defineProperty(URL, 'revokeObjectURL', originalRevokeObjectURL);
      else Reflect.deleteProperty(URL, 'revokeObjectURL');
    }
  });

  it('reports an expired session when no JWT is stored', async () => {
    (getStoredJwt as jest.Mock).mockResolvedValue(null);

    await expect(openSharedDocument(document)).rejects.toBeInstanceOf(SharedDocumentsSessionExpiredError);
    expect(FileSystem.downloadAsync).not.toHaveBeenCalled();
  });

  it('reports an expired session from the file endpoint and removes its temporary file', async () => {
    (FileSystem.downloadAsync as jest.Mock).mockResolvedValue({ status: 401, headers: {} });

    await expect(openSharedDocument(document)).rejects.toBeInstanceOf(SharedDocumentsSessionExpiredError);
    expect(FileSystem.deleteAsync).toHaveBeenCalledWith(expect.any(String), { idempotent: true });
  });

  it('removes its temporary file when there is no compatible Android viewer', async () => {
    Platform.OS = 'android';
    (IntentLauncher.startActivityAsync as jest.Mock).mockRejectedValue(new Error('no viewer'));

    await expect(openSharedDocument(document)).rejects.toThrow('No compatible app is available');
    expect(FileSystem.deleteAsync).toHaveBeenCalledWith(expect.any(String), { idempotent: true });
  });
});