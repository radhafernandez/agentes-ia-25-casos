"""Bóveda de refresh tokens de Salesforce: cifrado con la llave de la nube y ligado al usuario de Entra ID.

  aws    AWS KMS Encrypt/Decrypt con contexto de cifrado {"oid": <usuario>} (TOKEN_KMS_KEY_ID)
  gcp    Cloud KMS con datos autenticados adicionales = oid (TOKEN_KMS_KEY: projects/.../cryptoKeys/...)
  azure  sobre: AES-256-GCM con el oid como datos autenticados y la llave de datos envuelta con una llave RSA de
         Key Vault (RSA-OAEP-256; TOKEN_KEY_ID: https://<kv>.vault.azure.net/keys/<nombre>/<versión>)
  local  Fernet con TOKEN_VAULT_LOCAL_KEY (solo pruebas)

Solo la identidad del gateway puede descifrar: el runtime del agente lee el bucket pero no tiene permiso sobre la llave.
El archivo se guarda en sf/tokens/<sha256(oid)>.bin, sin el oid en claro.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os

from agentkit.storage import BlobStore


def _key(oid: str) -> str:
    return f"sf/tokens/{hashlib.sha256(oid.encode()).hexdigest()}.bin"


def _provider() -> str:
    return os.environ.get("TOKEN_VAULT", os.environ.get("AGENT_CLOUD", "local"))


def encrypt(oid: str, plaintext: str) -> bytes:
    p = _provider()
    if p == "aws":
        import boto3

        return boto3.client("kms").encrypt(KeyId=os.environ["TOKEN_KMS_KEY_ID"], Plaintext=plaintext.encode(), EncryptionContext={"oid": oid})["CiphertextBlob"]
    if p == "gcp":
        from google.cloud import kms

        return kms.KeyManagementServiceClient().encrypt(request={"name": os.environ["TOKEN_KMS_KEY"], "plaintext": plaintext.encode(),
                                                                 "additional_authenticated_data": oid.encode()}).ciphertext
    if p == "azure":
        from azure.identity import DefaultAzureCredential
        from azure.keyvault.keys.crypto import CryptographyClient, KeyWrapAlgorithm
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        dek, nonce = AESGCM.generate_key(bit_length=256), os.urandom(12)
        ct = AESGCM(dek).encrypt(nonce, json.dumps({"oid": oid, "t": plaintext}).encode(), oid.encode())
        res = CryptographyClient(os.environ["TOKEN_KEY_ID"], DefaultAzureCredential()).wrap_key(KeyWrapAlgorithm.rsa_oaep_256, dek)
        # se guarda la versión de la llave que envolvió: tras una rotación, se desenvuelve con esa misma versión
        return json.dumps({"kid": res.key_id, "wk": base64.b64encode(res.encrypted_key).decode(), "n": base64.b64encode(nonce).decode(),
                           "c": base64.b64encode(ct).decode()}).encode()
    from cryptography.fernet import Fernet

    return Fernet(os.environ["TOKEN_VAULT_LOCAL_KEY"].encode()).encrypt(json.dumps({"oid": oid, "t": plaintext}).encode())


def decrypt(oid: str, blob: bytes) -> str:
    p = _provider()
    if p == "aws":
        import boto3

        return boto3.client("kms").decrypt(CiphertextBlob=blob, EncryptionContext={"oid": oid})["Plaintext"].decode()
    if p == "gcp":
        from google.cloud import kms

        return kms.KeyManagementServiceClient().decrypt(request={"name": os.environ["TOKEN_KMS_KEY"], "ciphertext": blob,
                                                                 "additional_authenticated_data": oid.encode()}).plaintext.decode()
    if p == "azure":
        from azure.identity import DefaultAzureCredential
        from azure.keyvault.keys.crypto import CryptographyClient, KeyWrapAlgorithm
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        env = json.loads(blob)
        base_id = os.environ["TOKEN_KEY_ID"].rstrip("/")
        if not str(env.get("kid", "")).startswith(base_id + "/"):  # una versión de esta llave, no otra con prefijo igual
            raise PermissionError("el token fue cifrado con otra llave")
        dek = CryptographyClient(env["kid"], DefaultAzureCredential()).unwrap_key(KeyWrapAlgorithm.rsa_oaep_256, base64.b64decode(env["wk"])).key
        data = json.loads(AESGCM(dek).decrypt(base64.b64decode(env["n"]), base64.b64decode(env["c"]), oid.encode()))
    else:
        from cryptography.fernet import Fernet

        data = json.loads(Fernet(os.environ["TOKEN_VAULT_LOCAL_KEY"].encode()).decrypt(blob))
    if data["oid"] != oid:
        raise PermissionError("el token no pertenece a este usuario")
    return data["t"]


def save(store: BlobStore, oid: str, refresh_token: str, instance_url: str, sf_user_id: str) -> None:
    payload = json.dumps({"refresh_token": refresh_token, "instance_url": instance_url, "sf_user_id": sf_user_id})
    store.put(_key(oid), base64.b64encode(encrypt(oid, payload)), "application/octet-stream")


def load(store: BlobStore, oid: str) -> dict | None:
    try:
        blob = base64.b64decode(store.get(_key(oid)))
    except Exception:
        return None
    return json.loads(decrypt(oid, blob))


def forget(store: BlobStore, oid: str) -> None:
    store.delete(_key(oid))
