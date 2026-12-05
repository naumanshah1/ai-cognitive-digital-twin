import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { AuthProvider, useAuth } from '../context/AuthContext';
import { UserSettingsPage } from '../pages/user/UserSettingsPage';
import { api, ApiClientError } from '../services/api';

const AuthHarness = () => {
  const { isAuthenticated, token, logout } = useAuth();
  return (
    <div>
      <span data-testid="auth-state">{isAuthenticated ? 'authenticated' : 'signed-out'}</span>
      <span data-testid="auth-token">{token || 'none'}</span>
      <button type="button" onClick={() => void logout()}>
        Sign Out Harness
      </button>
    </div>
  );
};

describe('Frontend Authentication & Session Hardening Integration', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    sessionStorage.clear();
    sessionStorage.setItem('ai_twin_auth_token', 'jwt-active-session-token');
    sessionStorage.setItem('ai_twin_target_user', 'user_01');

    vi.spyOn(api, 'getCurrentUser').mockResolvedValue({
      id: 'user_01',
      username: 'alice',
      email: 'alice@example.com',
      display_name: 'Alice',
      role: 'user',
      is_active: true,
      created_at: new Date().toISOString(),
      roles: ['user'],
      authorized_scopes: ['user_01'],
    });
  });

  afterEach(() => {
    sessionStorage.clear();
  });

  it('calls backend logout before clearing local credentials', async () => {
    let tokenDuringLogoutCall: string | null = null;
    const logoutSpy = vi.spyOn(api, 'logout').mockImplementation(async () => {
      tokenDuringLogoutCall = sessionStorage.getItem('ai_twin_auth_token');
      return { message: 'Logged out successfully' };
    });

    render(
      <AuthProvider>
        <AuthHarness />
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByTestId('auth-state')).toHaveTextContent('authenticated');
    });

    fireEvent.click(screen.getByRole('button', { name: /sign out harness/i }));

    await waitFor(() => {
      expect(screen.getByTestId('auth-state')).toHaveTextContent('signed-out');
    });

    expect(logoutSpy).toHaveBeenCalledWith('jwt-active-session-token');
    expect(tokenDuringLogoutCall).toBe('jwt-active-session-token');
    expect(sessionStorage.getItem('ai_twin_auth_token')).toBeNull();
    expect(sessionStorage.getItem('ai_twin_target_user')).toBeNull();
  });

  it('clears local session cleanly if backend logout fails with network error', async () => {
    vi.spyOn(api, 'logout').mockRejectedValue(
      new ApiClientError(0, 'Network or connection failure while contacting server', 'NETWORK_ERROR')
    );

    render(
      <AuthProvider>
        <AuthHarness />
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByTestId('auth-state')).toHaveTextContent('authenticated');
    });

    fireEvent.click(screen.getByRole('button', { name: /sign out harness/i }));

    await waitFor(() => {
      expect(screen.getByTestId('auth-state')).toHaveTextContent('signed-out');
      expect(screen.getByTestId('auth-token')).toHaveTextContent('none');
    });

    expect(sessionStorage.getItem('ai_twin_auth_token')).toBeNull();
  });

  it('clears invalidated session and shows accurate message after password change', async () => {
    const cpSpy = vi.spyOn(api, 'changePassword').mockResolvedValue({
      message: 'Password changed successfully. Existing sessions have been invalidated.',
    });
    const logoutSpy = vi.spyOn(api, 'logout').mockResolvedValue({ message: 'ok' });

    render(
      <AuthProvider>
        <MemoryRouter>
          <UserSettingsPage />
          <AuthHarness />
        </MemoryRouter>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByTestId('auth-state')).toHaveTextContent('authenticated');
    });

    fireEvent.change(screen.getByPlaceholderText('Enter current password'), {
      target: { value: 'OldPass123!' },
    });
    fireEvent.change(screen.getByPlaceholderText('Enter new password'), {
      target: { value: 'NewStrongPass456!' },
    });
    fireEvent.change(screen.getByPlaceholderText('Confirm new password'), {
      target: { value: 'NewStrongPass456!' },
    });

    fireEvent.click(screen.getByRole('button', { name: /update password/i }));

    await waitFor(() => {
      expect(screen.getByText(/please sign in again with your new password/i)).toBeInTheDocument();
      expect(screen.getByTestId('auth-state')).toHaveTextContent('signed-out');
    });

    expect(cpSpy).toHaveBeenCalledWith(
      { current_password: 'OldPass123!', new_password: 'NewStrongPass456!' },
      'jwt-active-session-token'
    );
    // Do not call /logout against an already-revoked token
    expect(logoutSpy).not.toHaveBeenCalled();
    expect(sessionStorage.getItem('ai_twin_auth_token')).toBeNull();
  });

  it('retains session and surfaces backend error when password change fails', async () => {
    vi.spyOn(api, 'changePassword').mockRejectedValue(
      new ApiClientError(400, 'Current password is incorrect.', 'HTTP_400')
    );

    render(
      <AuthProvider>
        <MemoryRouter>
          <UserSettingsPage />
          <AuthHarness />
        </MemoryRouter>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByTestId('auth-state')).toHaveTextContent('authenticated');
    });

    fireEvent.change(screen.getByPlaceholderText('Enter current password'), {
      target: { value: 'WrongPass123!' },
    });
    fireEvent.change(screen.getByPlaceholderText('Enter new password'), {
      target: { value: 'NewStrongPass456!' },
    });
    fireEvent.change(screen.getByPlaceholderText('Confirm new password'), {
      target: { value: 'NewStrongPass456!' },
    });

    fireEvent.click(screen.getByRole('button', { name: /update password/i }));

    await waitFor(() => {
      expect(screen.getByText('Current password is incorrect.')).toBeInTheDocument();
    });

    expect(screen.getByTestId('auth-state')).toHaveTextContent('authenticated');
    expect(sessionStorage.getItem('ai_twin_auth_token')).toBe('jwt-active-session-token');
  });
});
