import axios from 'axios';
import { Platform } from 'react-native';
import * as FileSystem from 'expo-file-system/legacy';
import * as IntentLauncher from 'expo-intent-launcher';
import * as Sharing from 'expo-sharing';
import { authGet } from './apiClient';
import { getStoredJwt } from './auth';
import { getSimulateHeaders } from './simulateRole';

const API = process.env.EXPO_PUBLIC_BACKEND_URL;
const SHARED_DOCUMENTS_PATH = '/api/document-library/shared-with-me';

export interface SharedDocument {
  id: string;
  filename: string;
  size_bytes?: number;
  size?: number;
  folder_name?: string | null;
  folder_path?: string | null;
  shared_by?: string | null;
  shared_at?: string | null;
  shared_permission: 'view' | 'download' | string;
  can_open?: boolean;
}

export class SharedDocumentsSessionExpiredError extends Error {
  constructor() {
    super('SESSION_EXPIRED');
    this.name = 'SharedDocumentsSessionExpiredError';
  }
}

export async function listSharedDocuments(): Promise<SharedDocument[]> {
  const result = await authGet<SharedDocument[]>(SHARED_DOCUMENTS_PATH, { clientPlatform: 'mobile' });
  if (!result.ok) {
    if ('expired' in result) throw new SharedDocumentsSessionExpiredError();
    if ('rateLimited' in result) throw new Error(`Please wait ${result.retryAfter} seconds and try again.`);
    if (result.status === 403) throw new Error('You do not have permission to view shared documents.');
    throw new Error(result.error);
  }
  return Array.isArray(result.data) ? result.data : [];
}

function safeFilename(filename: string, id: string): string {
  const safe = (filename || `document-${id}`).replace(/[<>:"/\\|?*\u0000-\u001f]/g, '_').trim();
  return safe || `document-${id}`;
}

function contentType(headers: unknown, filename: string): string {
  const rawValue = headers && typeof headers === 'object' && 'content-type' in headers
    ? (headers as Record<string, unknown>)['content-type']
    : undefined;
  const value = typeof rawValue === 'string' ? rawValue.split(';')[0]?.trim() : undefined;
  if (value) return value;
  return filename.toLowerCase().endsWith('.pdf') ? 'application/pdf' : 'application/octet-stream';
}

function fileResponseError(status: number, action: 'open' | 'download'): Error {
  if (status === 401) return new SharedDocumentsSessionExpiredError();
  if (status === 403) {
    return new Error(`You no longer have permission to ${action === 'open' ? 'view' : 'download'} this document.`);
  }
  if (status === 404 || status === 410) return new Error('This document is no longer available.');
  if (status === 503) return new Error('File storage is temporarily unavailable. Please try again later.');
  return new Error(`Could not ${action} this document. Please try again.`);
}

async function fileRequestHeaders(token: string): Promise<Record<string, string>> {
  return {
    Authorization: `Bearer ${token}`,
    'X-Client-Platform': 'mobile',
    ...await getSimulateHeaders(),
  };
}

export async function downloadSharedDocument(document: SharedDocument): Promise<void> {
  if (document.shared_permission !== 'download') {
    throw new Error('This document is view only and cannot be downloaded.');
  }

  const token = await getStoredJwt();
  if (!token) throw new SharedDocumentsSessionExpiredError();

  const filename = safeFilename(document.filename, document.id);
  const url = `${API}${SHARED_DOCUMENTS_PATH}/files/${encodeURIComponent(document.id)}/download`;
  const headers = await fileRequestHeaders(token);

  if (Platform.OS === 'web') {
    try {
      const response = await axios.get(url, { headers, responseType: 'blob', timeout: 30_000 });
      const mimeType = contentType(response.headers, filename);
      const blob = new Blob([response.data], { type: mimeType });
      const objectUrl = URL.createObjectURL(blob);
      const link = window.document.createElement('a');
      link.href = objectUrl;
      link.download = filename;
      link.click();
      setTimeout(() => URL.revokeObjectURL(objectUrl), 30_000);
      return;
    } catch (error: any) {
      const status = error?.response?.status;
      if (typeof status === 'number') throw fileResponseError(status, 'download');
      throw error;
    }
  }

  if (!await Sharing.isAvailableAsync()) throw new Error('File sharing is unavailable on this device.');
  const cacheDirectory = FileSystem.cacheDirectory;
  if (!cacheDirectory) throw new Error('A temporary download location is unavailable on this device.');
  const localUri = `${cacheDirectory}${Date.now()}-${filename}`;

  try {
    const result = await FileSystem.downloadAsync(url, localUri, { headers });
    if (result.status < 200 || result.status >= 300) throw fileResponseError(result.status, 'download');
    const mimeType = contentType(result.headers || {}, filename);
    await Sharing.shareAsync(localUri, {
      mimeType,
      ...(mimeType === 'application/pdf' ? { UTI: 'com.adobe.pdf' } : {}),
      dialogTitle: 'Save shared document',
    });
  } finally {
    await FileSystem.deleteAsync(localUri, { idempotent: true }).catch(() => {});
  }
}

export async function openSharedDocument(document: SharedDocument): Promise<void> {
  let previewWindow: Window | null = null;
  if (Platform.OS === 'web') {
    previewWindow = window.open('about:blank', '_blank');
    if (!previewWindow) throw new Error('Allow pop-ups to open this document.');
  }

  try {
    const token = await getStoredJwt();
    if (!token) throw new SharedDocumentsSessionExpiredError();

    const filename = safeFilename(document.filename, document.id);
    const url = `${API}${SHARED_DOCUMENTS_PATH}/files/${encodeURIComponent(document.id)}/open`;
    const headers = await fileRequestHeaders(token);

    if (Platform.OS === 'web') {
      let response;
      try {
        response = await axios.get(url, { headers, responseType: 'blob', timeout: 30_000 });
      } catch (error: any) {
        const status = error?.response?.status;
        if (typeof status === 'number') throw fileResponseError(status, 'open');
        throw error;
      }
      const mimeType = contentType(response.headers, filename);
      const objectUrl = URL.createObjectURL(new Blob([response.data], { type: mimeType }));
      previewWindow!.opener = null;
      previewWindow!.location.href = objectUrl;
      setTimeout(() => URL.revokeObjectURL(objectUrl), 5 * 60_000);
      return;
    }

    const cacheDirectory = FileSystem.cacheDirectory;
    if (!cacheDirectory) throw new Error('A temporary preview location is unavailable on this device.');
    const localUri = `${cacheDirectory}${Date.now()}-${filename}`;

    try {
      const result = await FileSystem.downloadAsync(url, localUri, { headers });
      if (result.status < 200 || result.status >= 300) {
        throw fileResponseError(result.status, 'open');
      }

      const mimeType = contentType(result.headers || {}, filename);
      if (Platform.OS === 'android') {
        const contentUri = await FileSystem.getContentUriAsync(localUri);
        try {
          await IntentLauncher.startActivityAsync('android.intent.action.VIEW', {
            data: contentUri,
            flags: 1,
            type: mimeType,
          });
        } catch (error) {
          throw new Error('No compatible app is available to open this document.');
        }
      } else {
        if (!await Sharing.isAvailableAsync()) throw new Error('Document preview is unavailable on this device.');
        await Sharing.shareAsync(localUri, {
          mimeType,
          ...(mimeType === 'application/pdf' ? { UTI: 'com.adobe.pdf' } : {}),
          dialogTitle: 'Open shared document',
        });
      }
    } finally {
      await FileSystem.deleteAsync(localUri, { idempotent: true }).catch(() => {});
    }
  } catch (error: any) {
    previewWindow?.close();
    if (error?.response?.status === 401) throw new SharedDocumentsSessionExpiredError();
    throw error;
  }
}