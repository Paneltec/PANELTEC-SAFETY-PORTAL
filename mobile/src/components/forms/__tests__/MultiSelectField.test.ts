import {
  formatMultiSelectValue,
  getMultiSelectValues,
  toggleMultiSelectValue,
} from '../multiSelect';

describe('MultiSelectField selection helpers', () => {
  it('selects multiple options without losing existing selections', () => {
    const first = toggleMultiSelectValue([], 'Working at heights');
    const second = toggleMultiSelectValue(first, 'Confined space');

    expect(first).toEqual(['Working at heights']);
    expect(second).toEqual(['Working at heights', 'Confined space']);
  });

  it('allows an option to be deselected while retaining the others', () => {
    expect(toggleMultiSelectValue(['Working at heights', 'Confined space'], 'Working at heights'))
      .toEqual(['Confined space']);
  });

  it('does not change selections while locked', () => {
    const value = ['Working at heights'];

    expect(toggleMultiSelectValue(value, 'Confined space', true)).toEqual(value);
    expect(toggleMultiSelectValue(value, 'Confined space', true)).not.toBe(value);
  });

  it('formats selected values for review without treating commas as separators', () => {
    expect(formatMultiSelectValue(['Trenching, deep', 'Live electrical']))
      .toBe('Trenching, deep · Live electrical');
    expect(formatMultiSelectValue([])).toBeNull();
    expect(getMultiSelectValues(['Working at heights', 1])).toEqual(['Working at heights']);
  });
});