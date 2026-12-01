import os
from pathlib import Path
from time import time

import jwt
import pytest
from eth_typing import ChecksumAddress, HexStr
from httpx import AsyncClient, Response
from sw_utils.tests import faker

from src.common.auth import JWT_ALGORITHM, load_jwt_secret, load_sidecar_jwt_secrets
from src.common.tests.utils import create_jwt_token, patch_settings
from src.relayer.tests.utils import patch_vault_contract, setup_app_state


@pytest.fixture()
def withdraw_request(vault_address: ChecksumAddress, pubkey_1: HexStr) -> dict:
    return {
        'vault': vault_address,
        'public_keys': [pubkey_1],
        'amounts': [32000000000],
    }


@pytest.fixture()
def signatures_request(pubkey_1: HexStr, pubkey_2: HexStr) -> dict:
    """Request for unknown validator: passes validation and is skipped by the endpoint."""
    return {
        'share_index': 1,
        'shares': [
            {
                'public_key': pubkey_1,
                'public_key_shares': [{'share_index': 1, 'public_key_share': pubkey_2}],
                'exit_signature': faker.validator_signature(),
                'deposit_signature': faker.validator_signature(),
            }
        ],
    }


def _auth_headers(token: str) -> dict[str, str]:
    return {'Authorization': f'Bearer {token}'}


async def _post_withdraw(client: AsyncClient, request: dict, token: str | None = None) -> Response:
    headers = {'Authorization': f'Bearer {token}'} if token is not None else None
    with patch_vault_contract(validators_manager_nonce=1):
        return await client.post('/withdraw', json=request, headers=headers)


class TestVerifyOperatorJwt:
    async def test_valid_token(
        self, anonymous_client: AsyncClient, jwt_secret: bytes, withdraw_request: dict
    ) -> None:
        setup_app_state()

        token = create_jwt_token(jwt_secret)
        assert (await _post_withdraw(anonymous_client, withdraw_request, token)).status_code == 200

    async def test_missing_token(
        self, anonymous_client: AsyncClient, withdraw_request: dict
    ) -> None:
        setup_app_state()

        assert (await _post_withdraw(anonymous_client, withdraw_request)).status_code == 401

    async def test_wrong_scheme(
        self, anonymous_client: AsyncClient, jwt_secret: bytes, withdraw_request: dict
    ) -> None:
        setup_app_state()

        headers = {'Authorization': f'Basic {create_jwt_token(jwt_secret)}'}
        with patch_vault_contract(validators_manager_nonce=1):
            resp = await anonymous_client.post('/withdraw', json=withdraw_request, headers=headers)
        assert resp.status_code == 401

    async def test_wrong_secret(
        self, anonymous_client: AsyncClient, withdraw_request: dict
    ) -> None:
        setup_app_state()

        token = create_jwt_token(os.urandom(32))
        assert (await _post_withdraw(anonymous_client, withdraw_request, token)).status_code == 401

    async def test_unsigned_token(
        self, anonymous_client: AsyncClient, withdraw_request: dict
    ) -> None:
        setup_app_state()

        token = jwt.encode({'iat': int(time())}, None, algorithm='none')
        assert (await _post_withdraw(anonymous_client, withdraw_request, token)).status_code == 401

    async def test_missing_iat(
        self, anonymous_client: AsyncClient, jwt_secret: bytes, withdraw_request: dict
    ) -> None:
        setup_app_state()

        token = jwt.encode({}, jwt_secret, algorithm=JWT_ALGORITHM)
        assert (await _post_withdraw(anonymous_client, withdraw_request, token)).status_code == 401

    @pytest.mark.parametrize('iat_shift', [-30, 30])
    async def test_iat_within_tolerance(
        self,
        anonymous_client: AsyncClient,
        jwt_secret: bytes,
        iat_shift: int,
        withdraw_request: dict,
    ) -> None:
        setup_app_state()

        token = create_jwt_token(jwt_secret, iat=time() + iat_shift)
        assert (await _post_withdraw(anonymous_client, withdraw_request, token)).status_code == 200

    @pytest.mark.parametrize('iat_shift', [-61, 61])
    async def test_stale_token(
        self,
        anonymous_client: AsyncClient,
        jwt_secret: bytes,
        iat_shift: int,
        withdraw_request: dict,
    ) -> None:
        setup_app_state()

        token = create_jwt_token(jwt_secret, iat=time() + iat_shift)
        resp = await _post_withdraw(anonymous_client, withdraw_request, token)
        assert resp.status_code == 401

    async def test_string_iat(
        self, anonymous_client: AsyncClient, jwt_secret: bytes, withdraw_request: dict
    ) -> None:
        setup_app_state()

        token = jwt.encode({'iat': str(int(time()))}, jwt_secret, algorithm=JWT_ALGORITHM)
        assert (await _post_withdraw(anonymous_client, withdraw_request, token)).status_code == 200

        token = jwt.encode({'iat': str(int(time()) - 61)}, jwt_secret, algorithm=JWT_ALGORITHM)
        assert (await _post_withdraw(anonymous_client, withdraw_request, token)).status_code == 401

    @pytest.mark.parametrize('path', ['/register', '/fund', '/withdraw', '/consolidate'])
    async def test_manager_endpoints_protected(
        self, anonymous_client: AsyncClient, path: str
    ) -> None:
        setup_app_state()

        resp = await anonymous_client.post(path, json={})
        assert resp.status_code == 401

    async def test_info_not_protected(self, anonymous_client: AsyncClient) -> None:
        setup_app_state()

        resp = await anonymous_client.get('/info')
        assert resp.status_code == 200


class TestVerifySidecarJwt:
    @pytest.mark.parametrize('share_index', [1, 2, 3])
    async def test_valid_token(
        self,
        anonymous_client: AsyncClient,
        sidecar_jwt_secrets: dict[int, bytes],
        share_index: int,
    ) -> None:
        setup_app_state()

        token = create_jwt_token(sidecar_jwt_secrets[share_index], share_index=share_index)
        resp = await anonymous_client.get('/validators', headers=_auth_headers(token))
        assert resp.status_code == 200

    @pytest.mark.parametrize('path', ['/validators', '/signatures'])
    async def test_missing_token(self, anonymous_client: AsyncClient, path: str) -> None:
        setup_app_state()

        if path == '/validators':
            resp = await anonymous_client.get(path)
        else:
            # Auth is checked before body validation
            resp = await anonymous_client.post(path, json={})
        assert resp.status_code == 401

    async def test_wrong_secret(self, anonymous_client: AsyncClient) -> None:
        setup_app_state()

        token = create_jwt_token(os.urandom(32), share_index=1)
        resp = await anonymous_client.get('/validators', headers=_auth_headers(token))
        assert resp.status_code == 401

    async def test_secret_of_another_sidecar(
        self, anonymous_client: AsyncClient, sidecar_jwt_secrets: dict[int, bytes]
    ) -> None:
        setup_app_state()

        token = create_jwt_token(sidecar_jwt_secrets[2], share_index=1)
        resp = await anonymous_client.get('/validators', headers=_auth_headers(token))
        assert resp.status_code == 401

    async def test_unknown_share_index(
        self, anonymous_client: AsyncClient, sidecar_jwt_secrets: dict[int, bytes]
    ) -> None:
        setup_app_state()

        token = create_jwt_token(sidecar_jwt_secrets[1], share_index=4)
        resp = await anonymous_client.get('/validators', headers=_auth_headers(token))
        assert resp.status_code == 401

    @pytest.mark.parametrize('share_index', [None, '1', True, 1.0])
    async def test_invalid_share_index_claim(
        self,
        anonymous_client: AsyncClient,
        sidecar_jwt_secrets: dict[int, bytes],
        share_index: object,
    ) -> None:
        setup_app_state()

        claims: dict = {'iat': int(time())}
        if share_index is not None:
            claims['share_index'] = share_index
        token = jwt.encode(claims, sidecar_jwt_secrets[1], algorithm=JWT_ALGORITHM)
        resp = await anonymous_client.get('/validators', headers=_auth_headers(token))
        assert resp.status_code == 401

    async def test_unsigned_token(self, anonymous_client: AsyncClient) -> None:
        setup_app_state()

        token = jwt.encode({'iat': int(time()), 'share_index': 1}, None, algorithm='none')
        resp = await anonymous_client.get('/validators', headers=_auth_headers(token))
        assert resp.status_code == 401

    async def test_malformed_token(self, anonymous_client: AsyncClient) -> None:
        setup_app_state()

        resp = await anonymous_client.get('/validators', headers=_auth_headers('not-a-jwt'))
        assert resp.status_code == 401

    async def test_missing_iat(
        self, anonymous_client: AsyncClient, sidecar_jwt_secrets: dict[int, bytes]
    ) -> None:
        setup_app_state()

        token = jwt.encode({'share_index': 1}, sidecar_jwt_secrets[1], algorithm=JWT_ALGORITHM)
        resp = await anonymous_client.get('/validators', headers=_auth_headers(token))
        assert resp.status_code == 401

    @pytest.mark.parametrize('iat_shift', [-61, 61])
    async def test_stale_token(
        self,
        anonymous_client: AsyncClient,
        sidecar_jwt_secrets: dict[int, bytes],
        iat_shift: int,
    ) -> None:
        setup_app_state()

        token = create_jwt_token(sidecar_jwt_secrets[1], iat=time() + iat_shift, share_index=1)
        resp = await anonymous_client.get('/validators', headers=_auth_headers(token))
        assert resp.status_code == 401

    async def test_operator_token_rejected(
        self, anonymous_client: AsyncClient, jwt_secret: bytes
    ) -> None:
        setup_app_state()

        token = create_jwt_token(jwt_secret)
        resp = await anonymous_client.get('/validators', headers=_auth_headers(token))
        assert resp.status_code == 401

    async def test_sidecar_token_rejected_by_operator_endpoints(
        self,
        anonymous_client: AsyncClient,
        sidecar_jwt_secrets: dict[int, bytes],
        withdraw_request: dict,
    ) -> None:
        setup_app_state()

        token = create_jwt_token(sidecar_jwt_secrets[1], share_index=1)
        assert (await _post_withdraw(anonymous_client, withdraw_request, token)).status_code == 401

    async def test_submit_signatures(
        self, sidecar_client: AsyncClient, signatures_request: dict
    ) -> None:
        setup_app_state()

        resp = await sidecar_client.post('/signatures', json=signatures_request)
        assert resp.status_code == 200

    async def test_submit_signatures_for_another_share_index(
        self, sidecar_client: AsyncClient, signatures_request: dict
    ) -> None:
        setup_app_state()

        signatures_request['share_index'] = 2
        resp = await sidecar_client.post('/signatures', json=signatures_request)
        assert resp.status_code == 403


class TestLoadSidecarJwtSecrets:
    @staticmethod
    def _write_secrets(secrets_dir: Path, secrets: dict[str, bytes]) -> None:
        secrets_dir.mkdir(exist_ok=True)
        for name, secret in secrets.items():
            (secrets_dir / name).write_text(f'{secret.hex()}\n')

    def test_load(self, tmp_path: Path, jwt_secret: bytes) -> None:
        secrets = {1: os.urandom(32), 2: os.urandom(32), 1234: os.urandom(32)}
        self._write_secrets(tmp_path, {f'sidecar-{i}.hex': s for i, s in secrets.items()})
        # Files without `.hex` suffix are ignored
        (tmp_path / 'README').write_text('not a secret')

        with (
            patch_settings('sidecar_jwt_secrets_dir', str(tmp_path)),
            patch_settings('signature_threshold', 3),
        ):
            assert load_sidecar_jwt_secrets(jwt_secret) == secrets

    def test_missing_dir(self, tmp_path: Path, jwt_secret: bytes) -> None:
        with patch_settings('sidecar_jwt_secrets_dir', str(tmp_path / 'missing')):
            with pytest.raises(ValueError, match="Can't open sidecar JWT secrets directory"):
                load_sidecar_jwt_secrets(jwt_secret)

    @pytest.mark.parametrize(
        'file_name', ['1.hex', 'node-1.hex', 'sidecar--1.hex', 'sidecar-1.hex.hex', 'sidecar-.hex']
    )
    def test_invalid_file_name(self, tmp_path: Path, jwt_secret: bytes, file_name: str) -> None:
        self._write_secrets(tmp_path, {file_name: os.urandom(32)})

        with patch_settings('sidecar_jwt_secrets_dir', str(tmp_path)):
            with pytest.raises(ValueError, match='must be sidecar-<share_index>.hex'):
                load_sidecar_jwt_secrets(jwt_secret)

    def test_duplicate_share_index(self, tmp_path: Path, jwt_secret: bytes) -> None:
        self._write_secrets(
            tmp_path, {'sidecar-1.hex': os.urandom(32), 'sidecar-01.hex': os.urandom(32)}
        )

        with patch_settings('sidecar_jwt_secrets_dir', str(tmp_path)):
            with pytest.raises(ValueError, match='Duplicate sidecar JWT secret'):
                load_sidecar_jwt_secrets(jwt_secret)

    def test_below_threshold(self, tmp_path: Path, jwt_secret: bytes) -> None:
        self._write_secrets(
            tmp_path, {'sidecar-1.hex': os.urandom(32), 'sidecar-2.hex': os.urandom(32)}
        )

        with (
            patch_settings('sidecar_jwt_secrets_dir', str(tmp_path)),
            patch_settings('signature_threshold', 3),
        ):
            with pytest.raises(ValueError, match='expected at least SIGNATURE_THRESHOLD=3'):
                load_sidecar_jwt_secrets(jwt_secret)

    def test_same_secret_for_two_sidecars(self, tmp_path: Path, jwt_secret: bytes) -> None:
        secret = os.urandom(32)
        self._write_secrets(tmp_path, {'sidecar-1.hex': secret, 'sidecar-2.hex': secret})

        with (
            patch_settings('sidecar_jwt_secrets_dir', str(tmp_path)),
            patch_settings('signature_threshold', 2),
        ):
            with pytest.raises(ValueError, match='must be unique'):
                load_sidecar_jwt_secrets(jwt_secret)

    def test_operator_secret_reused(self, tmp_path: Path, jwt_secret: bytes) -> None:
        self._write_secrets(
            tmp_path, {'sidecar-1.hex': jwt_secret, 'sidecar-2.hex': os.urandom(32)}
        )

        with (
            patch_settings('sidecar_jwt_secrets_dir', str(tmp_path)),
            patch_settings('signature_threshold', 2),
        ):
            with pytest.raises(ValueError, match='differ from the Operator secret'):
                load_sidecar_jwt_secrets(jwt_secret)

    def test_invalid_secret(self, tmp_path: Path, jwt_secret: bytes) -> None:
        (tmp_path / 'sidecar-1.hex').write_text('not-a-hex-string')

        with patch_settings('sidecar_jwt_secrets_dir', str(tmp_path)):
            with pytest.raises(ValueError, match='must be a hex string'):
                load_sidecar_jwt_secrets(jwt_secret)


class TestLoadJwtSecret:
    @pytest.mark.parametrize('prefix', ['', '0x'])
    def test_load(self, tmp_path: Path, jwt_secret: bytes, prefix: str) -> None:
        secret_file = tmp_path / 'jwt.hex'
        secret_file.write_text(f'{prefix}{jwt_secret.hex()}\n')

        with patch_settings('jwt_secret_file', str(secret_file)):
            assert load_jwt_secret() == jwt_secret

    def test_missing_file(self, tmp_path: Path) -> None:
        with patch_settings('jwt_secret_file', str(tmp_path / 'missing.hex')):
            with pytest.raises(ValueError, match="Can't open JWT secret file"):
                load_jwt_secret()

    def test_not_hex(self, tmp_path: Path) -> None:
        secret_file = tmp_path / 'jwt.hex'
        secret_file.write_text('not-a-hex-string')

        with patch_settings('jwt_secret_file', str(secret_file)):
            with pytest.raises(ValueError, match='must be a hex string'):
                load_jwt_secret()

    def test_too_short(self, tmp_path: Path) -> None:
        secret_file = tmp_path / 'jwt.hex'
        secret_file.write_text(os.urandom(16).hex())

        with patch_settings('jwt_secret_file', str(secret_file)):
            with pytest.raises(ValueError, match='at least 32 bytes'):
                load_jwt_secret()
