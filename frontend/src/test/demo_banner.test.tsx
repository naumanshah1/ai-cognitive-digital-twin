import { render, screen, fireEvent } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, it, expect, beforeEach } from 'vitest';
import { DemoProvider } from '../context/DemoContext';
import { AuthProvider } from '../context/AuthContext';
import { DemoEnvironmentBanner } from '../components/common/DemoEnvironmentBanner';
import { PrivacyPage } from '../pages/public/PrivacyPage';
import { UserSettingsPage } from '../pages/user/UserSettingsPage';

describe('DemoEnvironmentBanner & DemoContext defaults', () => {
  beforeEach(() => {
    localStorage.clear();
  });

  it('defaults to Live Account Telemetry Mode in a fresh session and toggles cleanly', () => {
    render(
      <DemoProvider>
        <DemoEnvironmentBanner />
      </DemoProvider>
    );

    expect(screen.getByText('Live Account Telemetry Mode')).toBeInTheDocument();
    expect(screen.queryByText(/Demo Environment · Synthetic Data/i)).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Switch to Synthetic Demo Environment/i }));
    expect(screen.getByText(/Demo Environment · Synthetic Data/i)).toBeInTheDocument();
    expect(localStorage.getItem('cognitive_twin_demo_mode')).toBe('true');

    fireEvent.click(screen.getByRole('button', { name: /Live Mode/i }));
    expect(screen.getByText('Live Account Telemetry Mode')).toBeInTheDocument();
    expect(localStorage.getItem('cognitive_twin_demo_mode')).toBe('false');
  });

  it('accurately discloses real persisted telemetry alongside synthetic training in PrivacyPage and UserSettingsPage', () => {
    const { unmount } = render(
      <MemoryRouter>
        <PrivacyPage />
      </MemoryRouter>
    );
    expect(screen.getByText(/persisted daily behavioural telemetry/i)).toBeInTheDocument();
    expect(screen.getByText(/600,000 iterations/i)).toBeInTheDocument();
    expect(screen.queryByText(/utilizes synthetic benchmark telemetry/i)).not.toBeInTheDocument();
    unmount();

    render(
      <AuthProvider>
        <MemoryRouter>
          <UserSettingsPage />
        </MemoryRouter>
      </AuthProvider>
    );
    expect(screen.getByText(/Real Telemetry & Synthetic Model Training Boundary/i)).toBeInTheDocument();
    expect(screen.getByText(/never trained or retrained on your personal telemetry/i)).toBeInTheDocument();
  });
});
