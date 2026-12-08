export function getMultiSelectValues(value: unknown): string[] {
  return Array.isArray(value)
    ? value.filter((option): option is string => typeof option === 'string')
    : [];
}

export function toggleMultiSelectValue(value: unknown, option: string, locked = false): string[] {
  const selected = getMultiSelectValues(value);
  if (locked) return selected;
  return selected.includes(option)
    ? selected.filter((selectedOption) => selectedOption !== option)
    : [...selected, option];
}

export function formatMultiSelectValue(value: unknown): string | null {
  const selected = getMultiSelectValues(value);
  return selected.length > 0 ? selected.join(' · ') : null;
}