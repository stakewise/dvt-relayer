# DVT-relayer

DVT Relayer is a service providing validators' registration data to Stakewise v3-operator
in DVT setup.

As a general introduction in DVT read [the article](https://ethereum.org/en/staking/dvt/) on Ethereum web-site.
For technical details see [Obol docs](https://docs.obol.org/) or [SSV docs](https://docs.ssv.network/).

## Generating DV keystores

Distributed validator (DV) keystores are used:

* on DVT sidecars
* for Relayer testing

The easiest way to generate DV keys for testing is [Obol launchpad](https://hoodi.launchpad.obol.org/).
Works for Hoodi, Mainnet and Gnosis. Select appropriate network.
Then select "Create a distributed validator alone". Follow instructions. Use vault address as withdrawal address.

In production environment:

* Validators' keystores should be created via distributed key generation (DKG) procedure
* DVT Relayer should not have access to DV keystores.

## Setup

1. Install [poetry](https://python-poetry.org/)
2. Install dependencies: `poetry install`
3. `cp .env.example .env`
4. Fill .env file with appropriate values

## Run from sources

1. `eval $(poetry env activate)`
2. `export PYTHONPATH=.`
3. `python src/app.py`

## Run with Docker

```bash
export DVT_RELAYER_VERSION=v1.2.0
```

Pull the image:

```bash
docker pull europe-west4-docker.pkg.dev/stakewiselabs/public/dvt-relayer:$DVT_RELAYER_VERSION
```

You can also build the image from source:

```bash
docker build --pull -t europe-west4-docker.pkg.dev/stakewiselabs/public/dvt-relayer:$DVT_RELAYER_VERSION .
```

Run the container, mounting a directory with your `.env` and key files:

```bash
docker run --rm -ti \
  --env-file /path/to/.env \
  -v /path/to/data:/data \
  -p 8000:8000 \
  europe-west4-docker.pkg.dev/stakewiselabs/public/dvt-relayer:$DVT_RELAYER_VERSION
```

Set paths in `.env` to point inside the container, e.g.:

```ini
VALIDATORS_MANAGER_KEY_FILE=/data/validators-manager-key.json
VALIDATORS_MANAGER_PASSWORD_FILE=/data/validators-manager-password.txt
JWT_SECRET_FILE=/data/jwt.hex
SIDECAR_JWT_SECRETS_DIR=/data/sidecar-jwt
PUBLIC_KEYS_FILE=/data/public_keys.txt
```

## Authentication

Endpoints `/register`, `/fund`, `/withdraw` and `/consolidate` return Validators Manager signatures and should be accessible to the Operator only. They are protected with JWT auth:

1. Generate a shared secret: `openssl rand -hex 32 > jwt.hex`
2. Set `JWT_SECRET_FILE=jwt.hex` in the Relayer `.env`
3. Pass the same secret to the Operator

The Operator sends `Authorization: Bearer <token>` header, where token is signed with HS256 and contains `iat` claim (issued-at time, seconds). Tokens with `iat` differing from the Relayer time by more than `JWT_IAT_TOLERANCE` seconds (default 60) are rejected.

Endpoints used by DVT sidecars (`/validators`, `/signatures`) are protected with JWT auth too. Each sidecar has its own secret, bound to its share index:

1. Generate a secret per sidecar: `mkdir sidecar-jwt && openssl rand -hex 32 > sidecar-jwt/sidecar-<share_index>.hex`
2. Set `SIDECAR_JWT_SECRETS_DIR=sidecar-jwt` in the Relayer `.env`
3. Pass each secret to its sidecar only

Share index is `node_index + 1` for Obol and the operator ID for SSV, the same value the sidecar sends in `/signatures` requests. Secrets must differ from each other and from the Operator secret. The number of secrets must be at least `SIGNATURE_THRESHOLD`.

The sidecar token contains `share_index` claim in addition to `iat`. The Relayer verifies the token with the secret of that share index and rejects `/signatures` requests for a different share index.

`/info` is not protected.

## Test

Running the whole cluster of DVT sidecars locally may be cumbersome.
For testing purpose single sidecar may work on behalf of several DVT operators.
See [DVT sidecar readme](https://github.com/stakewise/dvt-operator-sidecar/blob/main/README.md) for details.

DVT sidecar:

1. Loads distributed validator (DV) keystores.
2. Retrieves validator data from the Relayer.
3. Submits deposit signature shares and exit signature shares to the Relayer on behalf of DVT operators.
