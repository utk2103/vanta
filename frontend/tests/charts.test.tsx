import { describe, expect, it } from 'vitest';
import { render } from '@testing-library/react';
import BitrateChart from '@/components/BitrateChart';
import ShotTimeline from '@/components/ShotTimeline';

describe('BitrateChart', () => {
  it('renders one <rect> per second', () => {
    const { container } = render(<BitrateChart bitratePerSec={[100, 200, 50, 400, 0]} />);
    expect(container.querySelectorAll('rect[data-sec]')).toHaveLength(5);
  });
});

describe('ShotTimeline', () => {
  it('renders N+1 segments for N cuts', () => {
    const { container } = render(<ShotTimeline duration={10} cuts={[2, 5.5, 8]} />);
    expect(container.querySelectorAll('[data-shot]')).toHaveLength(4);
  });

  it('renders one segment with no cuts', () => {
    const { container } = render(<ShotTimeline duration={10} cuts={[]} />);
    expect(container.querySelectorAll('[data-shot]')).toHaveLength(1);
  });
});
