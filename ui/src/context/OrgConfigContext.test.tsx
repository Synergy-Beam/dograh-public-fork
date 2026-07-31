import { render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { OrgConfigProvider, useOrgConfig } from './OrgConfigContext';

const {
    getCurrentOrganizationContextMock,
    getPreferencesMock,
    getProfileMock,
    getUserConfigurationsMock,
    useAuthMock,
} = vi.hoisted(() => ({
    getCurrentOrganizationContextMock: vi.fn(),
    getPreferencesMock: vi.fn(),
    getProfileMock: vi.fn(),
    getUserConfigurationsMock: vi.fn(),
    useAuthMock: vi.fn(),
}));

vi.mock('@/client/sdk.gen', () => ({
    getCurrentOrganizationContextApiV1OrganizationsContextGet: getCurrentOrganizationContextMock,
    getPreferencesApiV1OrganizationsPreferencesGet: getPreferencesMock,
    getProfileApiV1UserProfileGet: getProfileMock,
    getUserConfigurationsApiV1UserConfigurationsUserGet: getUserConfigurationsMock,
}));

vi.mock('@/lib/apiClient', () => ({
    createClientConfig: (config: unknown) => config,
    setupAuthInterceptor: vi.fn(),
}));

vi.mock('@/lib/auth', () => ({
    useAuth: useAuthMock,
}));

const profileFixture = (overrides: Record<string, unknown> = {}) => ({
    data: {
        id: 7,
        email: 'user@dev.com',
        first_name: 'Ada',
        last_name: 'Lovelace',
        is_superuser: false,
        auth_provider: 'local',
        can_change_password: true,
        ...overrides,
    },
    error: undefined,
});

function ContextState() {
    const { error, loading, isSuperuser, profile } = useOrgConfig();

    return (
        <div>
            <span data-testid="loading">{String(loading)}</span>
            <span data-testid="error">{error?.message ?? ''}</span>
            <span data-testid="is-superuser">{String(isSuperuser)}</span>
            <span data-testid="email">{profile?.email ?? ''}</span>
        </div>
    );
}

describe('OrgConfigProvider', () => {
    beforeEach(() => {
        vi.clearAllMocks();
        useAuthMock.mockReturnValue({
            user: { id: 'user-1', provider: 'local' },
            isAuthenticated: true,
            loading: false,
            getAccessToken: vi.fn(async () => 'token'),
            redirectToLogin: vi.fn(),
            logout: vi.fn(async () => undefined),
            provider: 'local',
        });
        getCurrentOrganizationContextMock.mockResolvedValue({
            data: {
                organization_id: 1,
                organization_provider_id: null,
                model_services: {
                    config_source: 'empty',
                    has_model_configuration_v2: false,
                    managed_service_version: null,
                    uses_managed_service_v2: false,
                },
            },
            error: undefined,
        });
        getUserConfigurationsMock.mockResolvedValue({
            data: {},
            error: undefined,
        });
        getPreferencesMock.mockResolvedValue({ data: {}, error: undefined });
        getProfileMock.mockResolvedValue(profileFixture());
    });

    it('surfaces an HTTP error returned while loading organization preferences', async () => {
        getPreferencesMock.mockResolvedValue({
            data: undefined,
            error: { detail: 'Preferences unavailable' },
        });

        render(
            <OrgConfigProvider>
                <ContextState />
            </OrgConfigProvider>,
        );

        await waitFor(() => {
            expect(screen.getByTestId('loading').textContent).toBe('false');
        });
        expect(screen.getByTestId('error').textContent).toBe('Preferences unavailable');
    });

    it('exposes the profile and defaults isSuperuser to false', async () => {
        render(
            <OrgConfigProvider>
                <ContextState />
            </OrgConfigProvider>,
        );

        await waitFor(() => {
            expect(screen.getByTestId('loading').textContent).toBe('false');
        });
        expect(screen.getByTestId('email').textContent).toBe('user@dev.com');
        expect(screen.getByTestId('is-superuser').textContent).toBe('false');
    });

    it('reports isSuperuser for a global admin', async () => {
        getProfileMock.mockResolvedValue(profileFixture({ is_superuser: true }));

        render(
            <OrgConfigProvider>
                <ContextState />
            </OrgConfigProvider>,
        );

        await waitFor(() => {
            expect(screen.getByTestId('is-superuser').textContent).toBe('true');
        });
    });

    it('treats a failed profile fetch as not-an-admin rather than a fatal error', async () => {
        // The account menu should quietly hide admin entries; the backend gates
        // them regardless. Blanking the whole app here would be worse.
        getProfileMock.mockResolvedValue({ data: undefined, error: { detail: 'nope' } });

        render(
            <OrgConfigProvider>
                <ContextState />
            </OrgConfigProvider>,
        );

        await waitFor(() => {
            expect(screen.getByTestId('loading').textContent).toBe('false');
        });
        expect(screen.getByTestId('error').textContent).toBe('');
        expect(screen.getByTestId('is-superuser').textContent).toBe('false');
    });
});
