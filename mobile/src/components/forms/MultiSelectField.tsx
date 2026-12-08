import React from 'react';
import { View, Text, TouchableOpacity, StyleSheet } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { Colors } from '../../theme/colors';
import { getMultiSelectValues, toggleMultiSelectValue } from './multiSelect';

interface Props {
  fieldId: string;
  options: string[];
  value: unknown;
  onChange: (value: string[]) => void;
  locked?: boolean;
}

export default function MultiSelectField({ fieldId, options, value, onChange, locked = false }: Props) {
  const selected = getMultiSelectValues(value);

  return (
    <View style={s.optionsWrap}>
      {options.map((option) => {
        const isSelected = selected.includes(option);
        return (
          <TouchableOpacity
            key={option}
            testID={`field-opt-${fieldId}-${option}`}
            style={[s.optionBtn, isSelected && s.optionBtnSelected, locked && s.optionBtnLocked]}
            onPress={() => onChange(toggleMultiSelectValue(value, option, locked))}
            disabled={locked}
            accessibilityRole="checkbox"
            accessibilityLabel={option}
            accessibilityState={{ checked: isSelected, disabled: locked }}
          >
            <Ionicons
              name={isSelected ? 'checkbox' : 'square-outline'}
              size={20}
              color={isSelected ? Colors.orange : Colors.textTertiary}
            />
            <Text style={s.optionText}>{option}</Text>
          </TouchableOpacity>
        );
      })}
    </View>
  );
}

const s = StyleSheet.create({
  optionsWrap: { gap: 8 },
  optionBtn: {
    minHeight: 48,
    flexDirection: 'row',
    alignItems: 'center',
    gap: 10,
    backgroundColor: Colors.surface,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: Colors.border,
    paddingHorizontal: 14,
    paddingVertical: 10,
  },
  optionBtnSelected: {
    backgroundColor: Colors.orangeSoft,
    borderColor: Colors.orange,
  },
  optionBtnLocked: { opacity: 0.6 },
  optionText: { flex: 1, fontSize: 14, color: Colors.ink, fontWeight: '600' },
});