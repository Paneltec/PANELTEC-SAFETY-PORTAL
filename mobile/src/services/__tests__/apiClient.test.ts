import { authGet } from '../apiClient';
import { getStoredJwt } from '../auth';
import { getSimulateHeaders } from '../simulateRole';

jest.mock('../auth', () => ({ getStoredJwt: jest.fn() }));
jest.mock('../simulateRole', () => ({ getSimulateHeaders: jest.fn() }));

describe('authGet', () => {
  const originalFetch = global.fetch;

  beforeEach(() => {
    jest.clearAllMocks();
    (getStoredJwt as jest.Mock).mockResolvedValue('jwt-token');
    (getSimulateHeaders as jest.Mock).mockResolvedValue({ 'X-Simulate-Role': 'paneltec_civil' });
    global.fetch = jest.fn().mockResolvedValue({
      status: 200,
      ok: true,
      json: jest.fn().mockResolvedValue([]),
    });
  });

  afterAll(() => {
    global.fetch = originalFetch;
  });

  it('sends mobile and simulated-role headers when requested', async () => {
    await expect(authGet('/api/document-library/shared-with-me', { clientPlatform: 'mobile' }))
      .resolves.toEqual({ ok: true, data: [] });

    expect(global.fetch).toHaveBeenCalledWith(
      expect.stringContaining('/api/document-library/shared-with-me'),
      expect.objectContaining({
        headers: {
          Authorization: 'Bearer jwt-token',
          'X-Client-Platform': 'mobile',
          'X-Simulate-Role': 'paneltec_civil',
        },
      }),
    );
  });
});