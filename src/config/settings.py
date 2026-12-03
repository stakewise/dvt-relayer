from decouple import Csv, config

from src.config.networks import NETWORKS, NetworkConfig

relayer_host: str = config('RELAYER_HOST', default='127.0.0.1')
relayer_port: int = config('RELAYER_PORT', cast=int, default=8000)

signature_threshold: int = config('SIGNATURE_THRESHOLD', cast=int)

network: str = config('NETWORK')
network_config: NetworkConfig = NETWORKS[network]

execution_endpoint: str = config('EXECUTION_ENDPOINT')
execution_timeout: int = config('EXECUTION_TIMEOUT', cast=int, default=60)
execution_retry_timeout: int = config('EXECUTION_RETRY_TIMEOUT', cast=int, default=60)

consensus_endpoint: str = config('CONSENSUS_ENDPOINT')
consensus_timeout: int = config('CONSENSUS_TIMEOUT', cast=int, default=60)
consensus_retry_timeout: int = config('CONSENSUS_RETRY_TIMEOUT', cast=int, default=60)

ipfs_fetch_endpoints: list[str] = config(
    'IPFS_FETCH_ENDPOINTS',
    cast=Csv(),
    default=','.join(
        [
            'https://ipfs.stakewise.io',
            'https://stakewise.myfilebase.com',
            'https://stakewise-ipfs.quicknode-ipfs.com',
            'https://gateway.pinata.cloud',
        ]
    ),
)
ipfs_timeout: int = config('IPFS_TIMEOUT', default=60, cast=int)
ipfs_retry_timeout: int = config('IPFS_RETRY_TIMEOUT', default=120, cast=int)

# logging
LOG_PLAIN = 'plain'
LOG_JSON = 'json'
LOG_DATE_FORMAT = '%Y-%m-%d %H:%M:%S'

log_level: str = config('LOG_LEVEL', default='INFO')
log_format: str = config('LOG_FORMAT', default=LOG_PLAIN)

sentry_dsn: str = config('SENTRY_DSN', default='')
sentry_environment = config('SENTRY_ENVIRONMENT', default='')

validator_lifetime: int = config('VALIDATOR_LIFETIME', default=3600, cast=int)

event_logs_max_concurrency: int = config('EVENT_LOGS_MAX_CONCURRENCY', default=4, cast=int)

validators_manager_key_file: str = config('VALIDATORS_MANAGER_KEY_FILE')
validators_manager_password_file: str = config('VALIDATORS_MANAGER_PASSWORD_FILE')

public_keys_file: str = config('PUBLIC_KEYS_FILE')

# JWT auth for validators manager endpoints
jwt_secret_file: str = config('JWT_SECRET_FILE')
# JWT auth for DVT sidecar endpoints. Directory with `sidecar-<share_index>.hex` secret files.
sidecar_jwt_secrets_dir: str = config('SIDECAR_JWT_SECRETS_DIR')
# Max allowed difference between token `iat` claim and current time, in seconds
jwt_iat_tolerance: int = config('JWT_IAT_TOLERANCE', cast=int, default=60)
if jwt_iat_tolerance <= 0:
    raise ValueError('JWT_IAT_TOLERANCE must be positive')
