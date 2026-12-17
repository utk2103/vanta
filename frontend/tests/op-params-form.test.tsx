import { describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import OpParamsForm, { DEFAULT_PARAMS } from '@/components/OpParamsForm';

describe('OpParamsForm', () => {
  it('falls back to the schema default when a number field is cleared', () => {
    const onChange = vi.fn();
    render(<OpParamsForm op="compress" params={{ ...DEFAULT_PARAMS.compress, max_mb: 8 }} onChange={onChange} />);
    fireEvent.change(screen.getByDisplayValue('8'), { target: { value: '' } });
    expect(onChange).toHaveBeenCalledWith(expect.objectContaining({ max_mb: 20 }));
  });
});
