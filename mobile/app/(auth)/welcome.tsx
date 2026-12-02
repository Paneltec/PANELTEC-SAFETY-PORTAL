/**
 * QR-Scan Device Provisioning — v58.13.132cj.
 *
 * First-launch only: scan an account QR code to pair the device.
 * If already paired, skip to PIN.
 */
import React, { useEffect, useRef, useState } from 'react';
import {
  View, Text, StyleSheet, TouchableOpacity, TextInput,
  KeyboardAvoidingView, Platform, ActivityIndicator, Linking,
} from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { useRouter } from 'expo-router';
import { Ionicons } from '@expo/vector-icons';
import { CameraView } from 'expo-camera';
import { useScannerCamera } from '../../src/hooks/useScannerCamera';
import { Colors } from '../../src/theme/colors';
import { isProvisioned, isPreviewSession, hasValidSession, redeemAccount, setAccountPin, pairWithPortalUser } from '../../src/services/auth';
import { classifyOnboardingQr } from '../../src/services/onboardingQr';
import * as Application from 'expo-application';
import { SHIP_LABEL } from '../../src/lib/version';

const SHOW_DEVICE_ID_OPTIONS = false;

export default function WelcomeScreen() {
  const router = useRouter();
  const insets = useSafeAreaInsets();
  const [checking, setChecking] = useState(true);
  const [manualId, setManualId] = useState('');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const camera = useScannerCamera();
  const provisioning = useRef(false);
  const [setup, setSetup] = useState<{ session: string; deviceId: string } | null>(null);
  const [newPin, setNewPin] = useState('');
  const [confirmPin, setConfirmPin] = useState('');
  const [scanPaused, setScanPaused] = useState(false);

  useEffect(() => {
    (async () => {
      // Preview bypass
      if (isPreviewSession()) {
        router.replace('/(tabs)/home');
        return;
      }
      // Website phone app pairs with the logged-in portal user (web only).
      if (await pairWithPortalUser()) {
        router.replace('/(tabs)/home');
        return;
      }
      // Already has a valid session? Go straight to home
      if (await hasValidSession()) {
        router.replace('/(tabs)/home');
        return;
      }
      // Already provisioned? Go to PIN
      if (await isProvisioned()) {
        router.replace('/(auth)/pin-entry');
        return;
      }
      setChecking(false);
    })();
  }, []);

  const handleProvision = async (deviceId: string) => {
    if (provisioning.current) return;
    const cleaned = deviceId.trim();
    if (!cleaned) {
      setError('Please scan a valid account QR.');
      return;
    }
    const qr = classifyOnboardingQr(cleaned);
    if (qr.kind === 'install') {
      setError('This QR installs the app only. Ask your supervisor for your account QR.');
      return;
    }
    if (qr.kind === 'device') {
      setError('This device ID QR cannot pair an account. Ask your supervisor for an account QR.');
      return;
    }
    if (qr.kind === 'url') {
      setError('This link is not a recognised account QR. Ask your supervisor for an account QR.');
      return;
    }
    provisioning.current = true;
    setSaving(true);
    setError('');
    try {
      if (qr.kind === 'account') {
        const platformId = Platform.OS === 'android' ? Application.getAndroidId() :
          Platform.OS === 'ios' ? await Application.getIosIdForVendorAsync() : globalThis.crypto?.randomUUID?.();
        if (!platformId) throw new Error('Unable to identify this device. Contact your supervisor.');
        const deviceId = `${platformId}_${Date.now().toString(36)}_${Math.random().toString(36).slice(2)}`;
        const session = await redeemAccount(qr.token, deviceId);
        setSetup({ session, deviceId });
        return;
      }
    } catch (e) {
      setError(qr.kind === 'account' ? (e instanceof Error && e.message !== 'Network request failed' ? e.message : 'Connection failed. The QR may have been used; ask your supervisor before trying again.') : 'Failed to save device ID');
    } finally {
      provisioning.current = false;
      setSaving(false);
    }
  };

  const finishSetup = async () => {
    if (!setup || saving) return;
    if (!/^\d{4}$/.test(newPin) || newPin !== confirmPin) {
      setError('Enter the same 4-digit PIN twice.');
      return;
    }
    setSaving(true);
    setError('');
    try {
      await setAccountPin(newPin, setup.deviceId, setup.session);
      setSetup(null);
      router.replace('/(tabs)/home');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not complete setup. Try again.');
    } finally { setSaving(false); }
  };

  if (checking) {
    return (
      <View testID="welcome-checking" style={[s.container, { paddingTop: insets.top + 60 }]}>
        <ActivityIndicator size="large" color={Colors.orange} />
        <Text style={s.checkText}>Checking device…</Text>
      </View>
    );
  }

  if (setup) return (
    <View style={[s.container, { paddingTop: insets.top + 60 }]}>
      <Text style={s.title}>Set your account PIN</Text>
      <Text style={s.subtitle}>Choose a 4-digit PIN. This replaces any existing mobile PIN for this account.</Text>
      <TextInput testID="account-pin" style={[s.input, s.pinInput]} value={newPin} onChangeText={setNewPin} placeholder="4-digit PIN" placeholderTextColor="rgba(255,255,255,0.3)" keyboardType="number-pad" maxLength={4} secureTextEntry />
      <TextInput testID="account-pin-confirm" style={[s.input, s.pinInput]} value={confirmPin} onChangeText={setConfirmPin} placeholder="Confirm PIN" placeholderTextColor="rgba(255,255,255,0.3)" keyboardType="number-pad" maxLength={4} secureTextEntry />
      {!!error && <Text style={s.error}>{error}</Text>}
      <TouchableOpacity testID="account-pin-submit" style={s.devBtn} disabled={saving} onPress={finishSetup}><Text style={s.devBtnText}>{saving ? 'Saving…' : 'Complete setup'}</Text></TouchableOpacity>
    </View>
  );

  return (
    <KeyboardAvoidingView
      behavior={Platform.OS === 'ios' ? 'padding' : 'height'}
      style={{ flex: 1 }}
    >
      <View testID="welcome-screen" style={[s.container, { paddingTop: insets.top + 32 }]}>
        {/* Header */}
        <View style={s.hero}>
          <View style={s.logoCircle}>
            <Ionicons name="qr-code" size={40} color={Colors.orange} />
          </View>
          <Text style={s.title}>Paneltec Group</Text>
          <Text style={s.subtitle}>
            Scan your account QR to pair this device.
          </Text>
        </View>

        {/* QR Scanner */}
        <View style={s.scanSection}>
          <View style={s.scanFrame}>
            {camera.cameraReady ? (
              <CameraView
                testID="welcome-camera"
                style={StyleSheet.absoluteFill}
                facing="back"
                barcodeScannerSettings={{ barcodeTypes: ['qr'] }}
                onMountError={camera.cameraFailed}
                onBarcodeScanned={saving || scanPaused ? undefined : ({ data }) => { setScanPaused(true); handleProvision(data); }}
              />
            ) : (
              <>
                <Ionicons name="scan-outline" size={40} color="rgba(255,255,255,0.4)" />
                <Text style={s.scanHint}>{camera.message}</Text>
                {camera.requesting ? <ActivityIndicator color={Colors.white} /> : camera.needsSettings ? (
                  <TouchableOpacity onPress={() => Linking.openSettings()}><Text style={s.cameraButton}>Open Settings</Text></TouchableOpacity>
                ) : camera.canRequest ? (
                  <TouchableOpacity testID="welcome-enable-camera" onPress={camera.enableCamera}><Text style={s.cameraButton}>{camera.requestLabel}</Text></TouchableOpacity>
                ) : null}
              </>
            )}
          </View>
        </View>

        {scanPaused && !saving && <TouchableOpacity onPress={() => { setError(''); setScanPaused(false); }}><Text style={s.cameraButton}>Scan again</Text></TouchableOpacity>}

        {!!error && (
          <Text testID="provision-error" style={s.error}>{error}</Text>
        )}

        {__DEV__ && SHOW_DEVICE_ID_OPTIONS && <View style={s.manualSection}>
          <Text style={s.manualLabel}>Or enter device ID manually:</Text>
          <View style={s.inputRow}>
            <TextInput
              testID="device-id-input"
              style={s.input}
              value={manualId}
              onChangeText={(t) => { setManualId(t); setError(''); }}
              placeholder="e.g. dev_abc123xyz"
              placeholderTextColor="rgba(255,255,255,0.3)"
              autoCapitalize="none"
              autoCorrect={false}
            />
            <TouchableOpacity
              testID="provision-btn"
              style={[s.goBtn, (!manualId.trim() || saving) && s.goBtnDisabled]}
              onPress={() => handleProvision(manualId)}
              disabled={!manualId.trim() || saving}
            >
              {saving ? (
                <ActivityIndicator size="small" color={Colors.white} />
              ) : (
                <Ionicons name="arrow-forward" size={22} color={Colors.white} />
              )}
            </TouchableOpacity>
          </View>
        </View>}

        {/* Dev shortcut: auto-provision with a generated ID */}
        {__DEV__ && SHOW_DEVICE_ID_OPTIONS && <TouchableOpacity
          testID="auto-provision-btn"
          style={s.devBtn}
          onPress={() => {
            const autoId = `dev_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 8)}`;
            handleProvision(autoId);
          }}
        >
          <Ionicons name="flash-outline" size={16} color={Colors.orange} />
          <Text style={s.devBtnText}>Quick setup (generate device ID)</Text>
        </TouchableOpacity>}

        <Text style={s.footer}>
          Your account QR links this phone to your account.{'\n'}
          Contact your supervisor if you don&apos;t have a QR code.
        </Text>

        <Text testID="welcome-version-label" style={s.versionFooter}>
          v{Application.nativeApplicationVersion || require('../../app.json').expo.version} · build {Application.nativeBuildVersion || require('../../app.json').expo.android.versionCode} · {SHIP_LABEL}
        </Text>
      </View>
    </KeyboardAvoidingView>
  );
}

const s = StyleSheet.create({
  pinInput: { flex: 0, height: 48, paddingVertical: 0, marginBottom: 10 },
  container: {
    flex: 1, backgroundColor: Colors.navy,
    paddingHorizontal: 24,
  },
  checkText: { color: 'rgba(255,255,255,0.6)', fontSize: 14, marginTop: 12, textAlign: 'center' },

  hero: { alignItems: 'center', marginBottom: 28, gap: 10 },
  logoCircle: {
    width: 80, height: 80, borderRadius: 40,
    backgroundColor: 'rgba(249,115,22,0.12)',
    alignItems: 'center', justifyContent: 'center',
    marginBottom: 8,
  },
  title: {
    color: Colors.white, fontSize: 26, fontWeight: '800', textAlign: 'center',
  },
  subtitle: {
    color: 'rgba(255,255,255,0.55)', fontSize: 14, textAlign: 'center',
    lineHeight: 20, maxWidth: 300,
  },

  scanSection: { alignItems: 'center', marginBottom: 24 },
  scanFrame: {
    width: 200, height: 200, borderRadius: 20,
    borderWidth: 2, borderColor: 'rgba(255,255,255,0.12)', borderStyle: 'dashed',
    alignItems: 'center', justifyContent: 'center', gap: 12, overflow: 'hidden',
  },
  scanHint: {
    color: 'rgba(255,255,255,0.35)', fontSize: 12, textAlign: 'center',
    lineHeight: 18, paddingHorizontal: 16,
  },
  cameraButton: { color: Colors.orange, fontSize: 14, fontWeight: '700' },

  manualSection: { marginBottom: 16, gap: 8 },
  manualLabel: {
    color: 'rgba(255,255,255,0.55)', fontSize: 12, fontWeight: '600',
    letterSpacing: 0.5, textTransform: 'uppercase',
  },
  inputRow: { flexDirection: 'row', gap: 10 },
  input: {
    flex: 1, backgroundColor: 'rgba(255,255,255,0.08)',
    borderRadius: 14, paddingHorizontal: 16, paddingVertical: 14,
    color: Colors.white, fontSize: 15,
    borderWidth: 1, borderColor: 'rgba(255,255,255,0.1)',
  },
  goBtn: {
    width: 52, height: 52, borderRadius: 14,
    backgroundColor: Colors.orange,
    alignItems: 'center', justifyContent: 'center',
  },
  goBtnDisabled: { opacity: 0.4 },
  error: { color: Colors.error, fontSize: 12, fontWeight: '600', marginTop: 4 },

  devBtn: {
    flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 8,
    paddingVertical: 14, borderRadius: 14,
    borderWidth: 1.5, borderColor: 'rgba(249,115,22,0.3)',
    backgroundColor: 'rgba(249,115,22,0.06)',
    marginBottom: 20,
  },
  devBtnText: { color: Colors.orange, fontSize: 14, fontWeight: '700' },

  footer: {
    color: 'rgba(255,255,255,0.3)', fontSize: 11, textAlign: 'center',
    lineHeight: 16, marginTop: 'auto', paddingBottom: 8,
  },
  versionFooter: {
    color: 'rgba(255,255,255,0.15)', fontSize: 10, textAlign: 'center',
    fontFamily: 'monospace', paddingBottom: 24,
  },
});
