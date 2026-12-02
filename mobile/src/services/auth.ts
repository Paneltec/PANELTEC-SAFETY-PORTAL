/**
 * Mobile auth service — v58.13.132cl.
 *
 * PIN-login flow using POST /api/auth/mobile/pin-login.
 * Device-hint flow using GET /api/auth/mobile/device-hint.
 * Role auto-detection from backend response.
 * Session token stored in expo-secure-store (native) / AsyncStorage (web).
 * Device ID persisted across sessions; session cleared on logout.
 */
import { Platform } from 'react-native';
import AsyncStorage from '@react-native-async-storage/async-storage';
const API = process.env.EXPO_PUBLIC_BACKEND_URL;

// ── Storage abstraction ──────────────────────────────────────────
// expo-secure-store for native (encrypted keychain), AsyncStorage for web.
let SecureStore: {
  getItemAsync?: (k: string) => Promise<string | null>;
  setItemAsync?: (k: string, v: string) => Promise<void>;
  deleteItemAsync?: (k: string) => Promise<void>;
} = {};

if (Platform.OS !== 'web') {
  try {
    // eslint-disable-next-line @typescript-eslint/no-require-imports
    SecureStore = require('expo-secure-store');
  } catch {
    SecureStore = {};
  }
}

const Storage = {
  async getItem(key: string): Promise<string | null> {
    if (SecureStore.getItemAsync && Platform.OS !== 'web') {
      try { return await SecureStore.getItemAsync(key); }
      catch { return AsyncStorage.getItem(key); }
    }
    return AsyncStorage.getItem(key);
  },
  async setItem(key: string, value: string): Promise<void> {
    if (SecureStore.setItemAsync && Platform.OS !== 'web') {
      try { await SecureStore.setItemAsync(key, value); return; }
      catch { /* fall through */ }
    }
    return AsyncStorage.setItem(key, value);
  },
  async deleteItem(key: string): Promise<void> {
    if (SecureStore.deleteItemAsync && Platform.OS !== 'web') {
      try { await SecureStore.deleteItemAsync(key); return; }
      catch { /* fall through */ }
    }
    return AsyncStorage.removeItem(key);
  },
};

// ── Keys ─────────────────────────────────────────────────────────
const KEYS = {
  sessionToken:    'paneltec_session_token',
  user:            'paneltec_user',
  roleId:          'paneltec_role_id',
  roleLabel:       'paneltec_role_label',
  deviceId:        'paneltec_device_id',
  orgId:           'paneltec_org_id',
  orgName:         'paneltec_org_name',
  permissions:     'paneltec_permissions',
  // Legacy keys for backward compat (preview mode, etc.)
  jwt:             'paneltec_jwt',
  employeeId:      'paneltec_employee_id',
  accountDevice:   'paneltec_account_device',
} as const;

// ── Types ────────────────────────────────────────────────────────
export type RoleId = 'admin' | 'paneltec_civil' | 'viatec_traffic' | 'external_contractor';

export interface PinLoginResponse {
  user_id: string;
  name: string;
  email: string;
  role_id: RoleId;
  role_label: string;
  org_id: string;
  org_name: string;
  session_token: string;
  session_token_expires_at: string;
  permissions_snapshot: Record<string, Record<string, boolean>>;
}

export interface DeviceHintResponse {
  bound: boolean;
  user_first_name?: string;
  role_label?: string;
  org_name?: string;
}

export interface PinLoginError {
  error: 'invalid_pin' | 'account_disabled' | 'pin_expired' | 'device_not_paired';
}

export interface RateLimitError {
  error: 'rate_limited';
  retry_after_seconds: number;
}

// ── Device ID ────────────────────────────────────────────────────
// Reserved for the phone app running inside the website (admin Phone App
// page). Must match backend `auth_mobile_pin.WEB_DEVICE_ID`. Never used
// by native builds.
export const WEB_DEVICE_ID = 'paneltec-website';
// Portal JWT key (frontend `lib/api.js` TOKEN_KEY) — same origin as /m/.
const PORTAL_TOKEN_KEY = 'paneltec_token';

export async function getDeviceId(): Promise<string | null> {
  return Storage.getItem(KEYS.deviceId);
}

export async function setDeviceId(id: string): Promise<void> {
  await Storage.setItem(KEYS.deviceId, id);
}

export async function isProvisioned(): Promise<boolean> {
  const id = await getDeviceId();
  return !!id;
}

export async function redeemAccount(token: string, deviceId: string): Promise<string> {
  const response = await fetch(`${API}/api/mobile/onboarding/redeem`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ token, device_id: deviceId }),
  });
  if (!response.ok) {
    if (response.status === 400) throw new Error('This account QR is invalid, expired or already used. Ask your supervisor for a new one.');
    throw new Error('Could not redeem the account QR. Ask your supervisor for help.');
  }
  const data = await response.json();
  if (typeof data.temp_session !== 'string' || !data.temp_session) throw new Error('Invalid response. Ask your supervisor for a new account QR.');
  return data.temp_session;
}

async function saveAccountSession(data: any): Promise<void> {
  if (typeof data.token !== 'string' || !data.token || !data.user?.id) throw new Error('Invalid server response');
  await Storage.setItem(KEYS.user, JSON.stringify(data.user));
  await Storage.setItem(KEYS.jwt, data.token);
  await Storage.setItem(KEYS.sessionToken, data.token);
}

export async function setAccountPin(pin: string, deviceId: string, tempSession: string): Promise<void> {
  const response = await fetch(`${API}/api/mobile/auth/pin-set`, {
    method: 'POST', headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${tempSession}` },
    body: JSON.stringify({ pin_hash: pin, device_id: deviceId }),
  });
  if (!response.ok) {
    if (response.status === 401) throw new Error('Setup expired. Ask your supervisor for a new account QR.');
    throw new Error('Could not set your PIN. Try again or contact your supervisor.');
  }
  const data = await response.json();
  await setDeviceId(deviceId);
  await Storage.setItem(KEYS.accountDevice, '1');
  await saveAccountSession(data);
}

export async function isAccountDevice(): Promise<boolean> {
  return (await Storage.getItem(KEYS.accountDevice)) === '1';
}

export async function accountPinLogin(pin: string, deviceId: string): Promise<'ok' | 'invalid' | 'locked' | 'unpaired' | 'network'> {
  try {
    const response = await fetch(`${API}/api/mobile/auth/pin-verify`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ pin_hash: pin, device_id: deviceId }),
    });
    if (response.status === 429) return 'locked';
    if (response.status === 401) return 'invalid';
    if (response.status === 403) {
      try {
        const error = (await response.json())?.detail?.error;
        if (error === 'device_not_paired') return 'unpaired';
      } catch { /* ignore */ }
    }
    if (!response.ok) return 'network';
    await saveAccountSession(await response.json());
    return 'ok';
  } catch { return 'network'; }
}

// ── Device Hint (v58.13.132cl) ───────────────────────────────────
// GET /api/auth/mobile/device-hint?device_id=<uuid>
// No auth. Returns {bound, user_first_name?, role_label?, org_name?}.
// In-memory cache for current session — doesn't re-fetch on every render.
let _hintCache: { deviceId: string; result: DeviceHintResponse } | null = null;

export async function fetchDeviceHint(deviceId?: string): Promise<DeviceHintResponse> {
  const id = deviceId || (await getDeviceId());
  if (!id) return { bound: false };

  // Return cached if same device_id
  if (_hintCache && _hintCache.deviceId === id) {
    return _hintCache.result;
  }

  try {
    const resp = await fetch(
      `${API}/api/auth/mobile/device-hint?device_id=${encodeURIComponent(id)}`,
      { method: 'GET' },
    );

    if (resp.status === 429) {
      // Rate limited — skip greeting, fall back to generic
      return { bound: false };
    }
    if (!resp.ok) {
      return { bound: false };
    }

    const data: DeviceHintResponse = await resp.json();
    _hintCache = { deviceId: id, result: data };
    return data;
  } catch {
    // Network error — skip greeting silently
    return { bound: false };
  }
}

/** Invalidate the in-memory hint cache (e.g. after "Not you?" reset). */
export function clearDeviceHintCache(): void {
  _hintCache = null;
}

// ── PIN Login ────────────────────────────────────────────────────
export async function pinLogin(
  pin: string,
  deviceId?: string,
): Promise<
  | { ok: true; data: PinLoginResponse }
  | { ok: false; error: 'invalid_pin' | 'account_disabled' | 'pin_expired' | 'device_not_paired' }
  | { ok: false; error: 'rate_limited'; retryAfterSeconds: number }
  | { ok: false; error: 'network' }
> {
  const device = deviceId || (await getDeviceId()) || undefined;
  try {
    const body: Record<string, unknown> = { pin };
    if (device) body.device_id = device;

    const resp = await fetch(`${API}/api/auth/mobile/pin-login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });

    if (resp.status === 429) {
      const retryHeader = resp.headers.get('Retry-After');
      let retryAfterSeconds = retryHeader ? parseInt(retryHeader, 10) : 60;
      try {
        const errBody = await resp.json();
        if (errBody?.detail?.retry_after_seconds) retryAfterSeconds = errBody.detail.retry_after_seconds;
      } catch { /* ignore */ }
      return { ok: false, error: 'rate_limited' as const, retryAfterSeconds };
    }

    if (resp.status === 401) {
      try {
        const errBody = await resp.json();
        const errorCode = errBody?.detail?.error || 'invalid_pin';
        return { ok: false, error: errorCode as 'invalid_pin' | 'account_disabled' | 'pin_expired' | 'device_not_paired' };
      } catch {
        return { ok: false, error: 'invalid_pin' as const };
      }
    }

    if (resp.status === 403) {
      try {
        const errBody = await resp.json();
        const errorCode = errBody?.detail?.error;
        if (errorCode === 'device_not_paired') {
          return { ok: false, error: 'device_not_paired' as const };
        }
      } catch { /* ignore */ }
    }

    if (!resp.ok) {
      return { ok: false, error: 'network' as const };
    }

    const data: PinLoginResponse = await resp.json();
    await storePinSession(data);
    return { ok: true, data };
  } catch {
    return { ok: false, error: 'network' as const };
  }
}

async function storePinSession(data: PinLoginResponse, base: Record<string, unknown> = {}): Promise<void> {
  await Storage.setItem(KEYS.sessionToken, data.session_token);
  await Storage.setItem(KEYS.jwt, data.session_token); // legacy compat
  await Storage.setItem(KEYS.user, JSON.stringify({
    ...base,
    id: data.user_id,
    name: data.name,
    email: data.email,
    role_id: data.role_id,
    role_label: data.role_label,
    org_id: data.org_id,
    org_name: data.org_name,
  }));
  await Storage.setItem(KEYS.roleId, data.role_id);
  await Storage.setItem(KEYS.roleLabel, data.role_label);
  await Storage.setItem(KEYS.orgId, data.org_id);
  await Storage.setItem(KEYS.orgName, data.org_name);
  if (data.permissions_snapshot) {
    await Storage.setItem(KEYS.permissions, JSON.stringify(data.permissions_snapshot));
  }
  // Invalidate hint cache so next login picks up the new binding
  clearDeviceHintCache();
}

// Website pairing — web build only. Pairs with the user logged into the
// portal (same origin) under WEB_DEVICE_ID, with no QR or PIN. Native
// builds return false immediately so their QR / PIN flows are unchanged.
export async function pairWithPortalUser(): Promise<boolean> {
  if (Platform.OS !== 'web') return false;
  let portalToken: string | null = null;
  let portalUser: Record<string, unknown> = {};
  try {
    portalToken = window.localStorage.getItem(PORTAL_TOKEN_KEY);
    const rawUser = window.localStorage.getItem(KEYS.user);
    if (rawUser) portalUser = JSON.parse(rawUser) || {};
  } catch { /* no browser storage */ }
  if (!portalToken) {
    await dropWebPairing();
    return false;
  }
  try {
    const resp = await fetch(`${API}/api/auth/mobile/web-session`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${portalToken}` },
    });
    if (!resp.ok) {
      if (resp.status === 401 || resp.status === 403) await dropWebPairing();
      return false;
    }
    const data: PinLoginResponse = await resp.json();
    if (typeof data.session_token !== 'string' || !data.session_token || !data.user_id) return false;
    // `paneltec_user` is shared with the portal on this origin — keep its
    // fields when it is the same person so the website isn't disturbed.
    await storePinSession(data, portalUser.id === data.user_id ? portalUser : {});
    await setDeviceId(WEB_DEVICE_ID);
    await Storage.deleteItem(KEYS.accountDevice);
    return true;
  } catch {
    return false;
  }
}

async function dropWebPairing(): Promise<void> {
  if ((await getDeviceId()) !== WEB_DEVICE_ID) return;
  await Storage.deleteItem(KEYS.sessionToken);
  await Storage.deleteItem(KEYS.jwt);
  await Storage.deleteItem(KEYS.deviceId);
  clearDeviceHintCache();
}

// ── Session Accessors ────────────────────────────────────────────
// Preview credentials are retired. Only the authenticated mobile session may write.
export async function getStoredJwt(): Promise<string | null> {
  return Storage.getItem(KEYS.sessionToken);
}
export function isPreviewSession(): boolean { return false; }
export async function getStoredUser(): Promise<any | null> {
  const raw = await Storage.getItem(KEYS.user);
  if (!raw) return null;
  try { return JSON.parse(raw); } catch { return null; }
}

export async function getStoredRole(): Promise<RoleId | null> {
  const role = await Storage.getItem(KEYS.roleId);
  if (role === 'admin' || role === 'paneltec_civil' || role === 'viatec_traffic' || role === 'external_contractor') {
    return role;
  }
  return null;
}

export async function getStoredRoleLabel(): Promise<string | null> {
  return Storage.getItem(KEYS.roleLabel);
}

export async function getPermissions(): Promise<Record<string, Record<string, boolean>> | null> {
  const raw = await Storage.getItem(KEYS.permissions);
  if (!raw) return null;
  try { return JSON.parse(raw); } catch { return null; }
}

export async function hasValidSession(): Promise<boolean> {
  const token = await Storage.getItem(KEYS.sessionToken);
  return !!token;
}

export async function isOnboarded(): Promise<boolean> {
  return hasValidSession();
}

// ── Logout ───────────────────────────────────────────────────────
// Clears session + role but PRESERVES device_id (device stays provisioned)
export async function clearSession(): Promise<void> {
  await Storage.deleteItem(KEYS.sessionToken);
  await Storage.deleteItem(KEYS.jwt);
  await Storage.deleteItem(KEYS.user);
  await Storage.deleteItem(KEYS.roleId);
  await Storage.deleteItem(KEYS.roleLabel);
  await Storage.deleteItem(KEYS.orgId);
  await Storage.deleteItem(KEYS.orgName);
  await Storage.deleteItem(KEYS.permissions);
  await Storage.deleteItem(KEYS.employeeId);
  // Clear web-only preview session keys (sessionStorage)
  if (Platform.OS === 'web') {
    try {
      sessionStorage.removeItem('paneltec_preview_jwt');
      sessionStorage.removeItem('paneltec_preview_user');
    } catch { /* noop — SSR or non-browser */ }
  }
  clearDeviceHintCache();
}

// Full wipe — also removes device_id (re-provisioning required)
export async function fullWipe(): Promise<void> {
  await clearSession();
  await Storage.deleteItem(KEYS.deviceId);
  await Storage.deleteItem(KEYS.accountDevice);
  clearDeviceHintCache();
}

// ── Legacy shims (keep existing consumers working) ───────────────
export async function logout(): Promise<void> {
  return clearSession();
}
