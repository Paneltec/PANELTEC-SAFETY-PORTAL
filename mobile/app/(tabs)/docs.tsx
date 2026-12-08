/**
 * Documents tab — files shared with the signed-in user.
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  ActivityIndicator, Alert, Modal, RefreshControl, ScrollView, StyleSheet, Text, TextInput, TouchableOpacity, View,
} from 'react-native';
import { useRouter } from 'expo-router';
import { useQuery } from '@tanstack/react-query';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { Ionicons } from '@expo/vector-icons';
import { Colors } from '../../src/theme/colors';
import { clearSession } from '../../src/services/auth';
import {
  downloadSharedDocument,
  listSharedDocuments,
  openSharedDocument,
  SharedDocumentsSessionExpiredError,
  type SharedDocument,
} from '../../src/services/sharedDocuments';

function formatSize(bytes?: number): string {
  if (bytes == null || !Number.isFinite(bytes)) return '';
  if (bytes < 1024) return `${bytes} B`;
  const units = ['KB', 'MB', 'GB'];
  let size = bytes / 1024;
  let unitIndex = 0;
  while (size >= 1024 && unitIndex < units.length - 1) {
    size /= 1024;
    unitIndex += 1;
  }
  return `${size.toFixed(size >= 10 ? 0 : 1)} ${units[unitIndex]}`;
}

function formatDate(value?: string | null): string {
  if (!value) return '';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? '' : date.toLocaleDateString();
}

function categoryPath(document: SharedDocument): string {
  return document.folder_path?.trim() || document.folder_name?.trim() || 'Uncategorised';
}

export default function DocsScreen() {
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const [search, setSearch] = useState('');
  const [refreshing, setRefreshing] = useState(false);
  const [downloadingId, setDownloadingId] = useState<string | null>(null);
  const [openingId, setOpeningId] = useState<string | null>(null);
  const [selectedCategory, setSelectedCategory] = useState<string | null>(null);
  const [categoryPickerOpen, setCategoryPickerOpen] = useState(false);
  const { data: documents = [], isLoading, isError, error, refetch } = useQuery<SharedDocument[], Error>({
    queryKey: ['shared-documents'],
    queryFn: listSharedDocuments,
    staleTime: 60_000,
    retry: (failureCount, queryError) => !(queryError instanceof SharedDocumentsSessionExpiredError) && failureCount < 2,
  });

  const handleExpired = useCallback(async () => {
    await clearSession();
    router.replace({ pathname: '/(auth)/pin-entry', params: { reason: 'session_expired' } } as never);
  }, [router]);

  useEffect(() => {
    if (isError && error instanceof SharedDocumentsSessionExpiredError) void handleExpired();
  }, [isError, error, handleExpired]);

  const categories = useMemo(() => {
    const names = new Set(documents.map(categoryPath));
    return [...names].sort((a, b) => a.localeCompare(b));
  }, [documents]);

  const matchingDocuments = useMemo(() => {
    const query = search.trim().toLowerCase();
    if (!query) return documents;
    return documents.filter((document) => [
      document.filename,
      document.folder_path,
      document.folder_name,
      document.shared_by,
      document.shared_at,
    ].some((value) => value?.toLowerCase().includes(query)));
  }, [documents, search]);

  const categoryCounts = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const document of matchingDocuments) {
      const category = categoryPath(document);
      counts[category] = (counts[category] || 0) + 1;
    }
    return counts;
  }, [matchingDocuments]);

  const filteredDocuments = useMemo(() => (
    selectedCategory
      ? matchingDocuments.filter((document) => categoryPath(document) === selectedCategory)
      : matchingDocuments
  ), [matchingDocuments, selectedCategory]);

  const availableCategories = categories.filter((category) => !search.trim() || (categoryCounts[category] || 0) > 0);

  const onRefresh = useCallback(async () => {
    setRefreshing(true);
    try { await refetch(); }
    finally { setRefreshing(false); }
  }, [refetch]);

  const handlePickCategory = (category: string | null) => {
    setSelectedCategory(category);
    setCategoryPickerOpen(false);
  };

  const onDownload = useCallback(async (document: SharedDocument) => {
    setDownloadingId(document.id);
    try {
      await downloadSharedDocument(document);
    } catch (downloadError: any) {
      if (downloadError instanceof SharedDocumentsSessionExpiredError) {
        await handleExpired();
      } else {
        Alert.alert('Download failed', downloadError?.message || 'Could not download this document. Please try again.');
      }
    } finally {
      setDownloadingId(null);
    }
  }, [handleExpired]);

  const onOpen = useCallback(async (document: SharedDocument) => {
    setOpeningId(document.id);
    try {
      await openSharedDocument(document);
    } catch (openError: any) {
      if (openError instanceof SharedDocumentsSessionExpiredError) {
        await handleExpired();
      } else {
        Alert.alert('Open failed', openError?.message || 'Could not open this document. Please try again.');
      }
    } finally {
      setOpeningId(null);
    }
  }, [handleExpired]);

  return (
    <View testID="documents-screen" style={[styles.container, { paddingTop: insets.top }]}>
      <View style={styles.header}>
        <Text style={styles.title}>Documents</Text>
        <Text style={styles.subtitle}>{documents.length} shared documents across {categories.length} categories</Text>
      </View>

      <View style={styles.searchWrap}>
        <Ionicons name="search-outline" size={18} color={Colors.textTertiary} />
        <TextInput
          testID="documents-search-input"
          style={styles.searchInput}
          placeholder="Search shared documents..."
          placeholderTextColor={Colors.textTertiary}
          value={search}
          onChangeText={setSearch}
          returnKeyType="search"
          autoCorrect={false}
        />
        {search.length > 0 && (
          <TouchableOpacity testID="documents-search-clear" onPress={() => setSearch('')} accessibilityRole="button" accessibilityLabel="Clear search">
            <Ionicons name="close-circle" size={18} color={Colors.textTertiary} />
          </TouchableOpacity>
        )}
      </View>

      <TouchableOpacity
        testID="documents-category-filter"
        style={styles.categoryFilter}
        onPress={() => setCategoryPickerOpen(true)}
        activeOpacity={0.7}
      >
        <Text style={styles.categoryFilterText} numberOfLines={1}>
          {selectedCategory ? `${selectedCategory} (${categoryCounts[selectedCategory] || 0})` : `All categories (${matchingDocuments.length})`}
        </Text>
        <Ionicons name="chevron-down" size={14} color={Colors.textTertiary} />
      </TouchableOpacity>

      <ScrollView
        contentContainerStyle={[styles.scrollContent, { paddingBottom: insets.bottom + 24 }]}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} tintColor={Colors.orange} />}
        testID="shared-documents-scroll"
      >
        {isLoading ? (
          <View style={styles.stateCard}>
            <ActivityIndicator color={Colors.orange} />
            <Text style={styles.stateText}>Loading shared documents…</Text>
          </View>
        ) : isError ? (
          <View style={styles.stateCard}>
            <Ionicons name="cloud-offline-outline" size={30} color={Colors.error} />
            <Text style={styles.stateTitle}>Could not load documents</Text>
            <Text style={styles.stateText}>{error?.message || 'Check your connection and try again.'}</Text>
            <TouchableOpacity style={styles.retryButton} onPress={() => void refetch()} accessibilityRole="button">
              <Text style={styles.retryText}>Try again</Text>
            </TouchableOpacity>
          </View>
        ) : documents.length === 0 ? (
          <View style={styles.stateCard}>
            <Ionicons name="folder-open-outline" size={34} color={Colors.muted} />
            <Text style={styles.stateTitle}>No documents shared yet</Text>
            <Text style={styles.stateText}>When an administrator shares a document with you or all workers, it will appear here.</Text>
          </View>
        ) : filteredDocuments.length === 0 ? (
          <View testID="documents-filter-empty" style={styles.stateCard}>
            <Ionicons name="search-outline" size={34} color={Colors.textTertiary} />
            <Text style={styles.stateTitle}>No matching documents</Text>
            <Text style={styles.stateText}>
              {search.trim()
                ? `No shared documents match “${search.trim()}”${selectedCategory ? ` in ${selectedCategory}` : ''}.`
                : `No documents are available in ${selectedCategory}.`}
            </Text>
          </View>
        ) : (
          <View style={styles.list}>
            {!!search.trim() && <Text style={styles.resultLabel}>{filteredDocuments.length} result{filteredDocuments.length !== 1 ? 's' : ''}</Text>}
            {filteredDocuments.map((document) => {
              const canOpen = document.can_open === true;
              const canDownload = canOpen && document.shared_permission === 'download';
              const size = formatSize(document.size_bytes ?? document.size);
              const sharedDate = formatDate(document.shared_at);
              const category = categoryPath(document);
              const detail = [category, size, sharedDate && `Shared ${sharedDate}`].filter(Boolean).join(' · ');
              return (
                <View key={document.id} style={styles.documentCard} testID={`shared-document-${document.id}`}>
                  <View style={styles.fileIcon}>
                    <Ionicons name="document-text-outline" size={23} color={Colors.orange} />
                  </View>
                  <View style={styles.documentInfo}>
                    <Text style={styles.filename} numberOfLines={2}>{document.filename || 'Untitled document'}</Text>
                    {!!detail && <Text style={styles.metadata} numberOfLines={2}>{detail}</Text>}
                    {!!document.shared_by && <Text style={styles.metadata} numberOfLines={1}>Shared by {document.shared_by}</Text>}
                    <View style={[styles.permissionBadge, canDownload ? styles.downloadBadge : styles.viewBadge]}>
                      <Ionicons
                        name={!canOpen ? 'lock-closed-outline' : canDownload ? 'download-outline' : 'eye-outline'}
                        size={13}
                        color={!canOpen ? Colors.error : canDownload ? Colors.green : Colors.onCardMuted}
                      />
                      <Text style={[styles.permissionText, canDownload ? styles.downloadPermission : styles.viewPermission]}>
                        {!canOpen ? 'Open unavailable' : canDownload ? 'Download allowed' : 'View only'}
                      </Text>
                    </View>
                  </View>
                  <View style={styles.actions}>
                    {canOpen && (
                      <TouchableOpacity
                        style={styles.openButton}
                        onPress={() => void onOpen(document)}
                        disabled={openingId === document.id || downloadingId === document.id}
                        accessibilityRole="button"
                        accessibilityLabel={`Open ${document.filename}`}
                        testID={`shared-open-${document.id}`}
                      >
                        {openingId === document.id
                          ? <ActivityIndicator size="small" color={Colors.white} />
                          : <Ionicons name="open-outline" size={19} color={Colors.white} />}
                      </TouchableOpacity>
                    )}
                    {canDownload && (
                      <TouchableOpacity
                        style={styles.downloadButton}
                        onPress={() => void onDownload(document)}
                        disabled={downloadingId === document.id || openingId === document.id}
                        accessibilityRole="button"
                        accessibilityLabel={`Download ${document.filename}`}
                        testID={`shared-download-${document.id}`}
                      >
                        {downloadingId === document.id
                          ? <ActivityIndicator size="small" color={Colors.white} />
                          : <Ionicons name="download-outline" size={19} color={Colors.white} />}
                      </TouchableOpacity>
                    )}
                  </View>
                </View>
              );
            })}
          </View>
        )}
        <View style={{ height: 24 }} />
      </ScrollView>

      <Modal visible={categoryPickerOpen} transparent animationType="fade" onRequestClose={() => setCategoryPickerOpen(false)}>
        <TouchableOpacity style={styles.modalBackground} activeOpacity={1} onPress={() => setCategoryPickerOpen(false)}>
          <View style={styles.modalSheet}>
            <Text style={styles.modalTitle}>Filter by category</Text>
            <ScrollView style={{ flexGrow: 0 }} bounces={false}>
              <TouchableOpacity testID="documents-category-all" style={styles.modalRow} onPress={() => handlePickCategory(null)}>
                <Text style={[styles.modalRowText, !selectedCategory && styles.modalRowActive]}>All categories</Text>
                <Text style={styles.modalRowCount}>{matchingDocuments.length}</Text>
                {!selectedCategory && <Ionicons name="checkmark" size={18} color={Colors.orange} />}
              </TouchableOpacity>
              {availableCategories.map((category) => {
                const active = selectedCategory === category;
                return (
                  <TouchableOpacity
                    key={category}
                    testID={`documents-category-${category.toLowerCase().replace(/[^a-z0-9]+/g, '-')}`}
                    style={styles.modalRow}
                    onPress={() => handlePickCategory(category)}
                  >
                    <Text style={[styles.modalRowText, active && styles.modalRowActive]}>{category}</Text>
                    <Text style={styles.modalRowCount}>{categoryCounts[category] || 0}</Text>
                    {active && <Ionicons name="checkmark" size={18} color={Colors.orange} />}
                  </TouchableOpacity>
                );
              })}
            </ScrollView>
          </View>
        </TouchableOpacity>
      </Modal>
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: Colors.navyLight },
  header: { backgroundColor: Colors.navy, paddingHorizontal: 20, paddingTop: 16, paddingBottom: 18 },
  title: { color: Colors.white, fontSize: 26, fontWeight: '800' },
  subtitle: { color: 'rgba(255,255,255,0.5)', fontSize: 14, fontWeight: '500', marginTop: 2 },
  searchWrap: {
    flexDirection: 'row', alignItems: 'center', gap: 8,
    backgroundColor: Colors.surface, borderRadius: 14,
    marginHorizontal: 16, marginTop: 12, marginBottom: 8,
    paddingHorizontal: 14, paddingVertical: 12,
    borderWidth: 1, borderColor: Colors.border,
  },
  searchInput: { flex: 1, fontSize: 16, color: Colors.ink, padding: 0 },
  categoryFilter: {
    flexDirection: 'row', alignItems: 'center', gap: 6,
    marginHorizontal: 16, marginBottom: 8, paddingHorizontal: 12, paddingVertical: 8,
    backgroundColor: Colors.surface, borderRadius: 10, borderWidth: 1, borderColor: Colors.border,
    alignSelf: 'flex-start', maxWidth: '90%',
  },
  categoryFilterText: { fontSize: 13, fontWeight: '600', color: Colors.ink },
  scrollContent: { flexGrow: 1, paddingHorizontal: 18, paddingTop: 8, gap: 16 },
  list: { gap: 12 },
  resultLabel: { color: 'rgba(255,255,255,0.55)', fontSize: 12, fontWeight: '600', letterSpacing: 0.5 },
  documentCard: {
    flexDirection: 'row', alignItems: 'center', gap: 12, padding: 14,
    backgroundColor: Colors.surface, borderRadius: 14, borderWidth: 1, borderColor: Colors.border,
  },
  fileIcon: {
    width: 42, height: 42, alignItems: 'center', justifyContent: 'center',
    backgroundColor: Colors.orangeSoft, borderRadius: 12,
  },
  documentInfo: { flex: 1, gap: 5 },
  actions: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  filename: { color: Colors.ink, fontSize: 15, fontWeight: '700' },
  metadata: { color: Colors.textTertiary, fontSize: 12, lineHeight: 17 },
  permissionBadge: {
    alignSelf: 'flex-start', flexDirection: 'row', alignItems: 'center', gap: 4,
    paddingHorizontal: 8, paddingVertical: 4, borderRadius: 20,
  },
  downloadBadge: { backgroundColor: Colors.greenSoft },
  viewBadge: { backgroundColor: Colors.navyLight },
  permissionText: { fontSize: 11, fontWeight: '700' },
  downloadPermission: { color: Colors.green },
  viewPermission: { color: Colors.textTertiary },
  downloadButton: {
    width: 42, height: 42, borderRadius: 12, backgroundColor: Colors.orange,
    alignItems: 'center', justifyContent: 'center',
  },
  openButton: {
    width: 42, height: 42, borderRadius: 12, backgroundColor: Colors.navy,
    alignItems: 'center', justifyContent: 'center',
  },
  stateCard: {
    minHeight: 190, alignItems: 'center', justifyContent: 'center', gap: 10,
    padding: 22, backgroundColor: 'rgba(255,255,255,0.06)', borderRadius: 16,
    borderWidth: 1, borderColor: 'rgba(255,255,255,0.1)',
  },
  stateTitle: { color: Colors.white, fontSize: 16, fontWeight: '700', textAlign: 'center' },
  stateText: { color: 'rgba(255,255,255,0.65)', fontSize: 13, lineHeight: 19, textAlign: 'center' },
  retryButton: { marginTop: 4, paddingHorizontal: 18, paddingVertical: 10, borderRadius: 10, backgroundColor: Colors.orange },
  retryText: { color: Colors.white, fontSize: 13, fontWeight: '700' },
  modalBackground: { flex: 1, backgroundColor: 'rgba(0,0,0,0.5)', justifyContent: 'flex-end' },
  modalSheet: { backgroundColor: Colors.surface, borderTopLeftRadius: 20, borderTopRightRadius: 20, paddingTop: 16, paddingBottom: 32, maxHeight: '70%' },
  modalTitle: { fontSize: 16, fontWeight: '800', color: Colors.ink, paddingHorizontal: 20, marginBottom: 8 },
  modalRow: { flexDirection: 'row', alignItems: 'center', gap: 10, paddingHorizontal: 20, paddingVertical: 12 },
  modalRowText: { flex: 1, fontSize: 15, fontWeight: '600', color: Colors.ink },
  modalRowActive: { fontWeight: '800' },
  modalRowCount: { fontSize: 13, fontWeight: '600', color: Colors.textTertiary, marginRight: 4 },
});
