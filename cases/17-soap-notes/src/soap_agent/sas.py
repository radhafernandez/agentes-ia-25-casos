"""SAS de delegación de usuario para Azure AI Speech (firmada con la identidad del agente)."""

from __future__ import annotations


def user_delegation_sas(cred, url: str, write: bool) -> str:
    """SAS de delegación de usuario (firmada con la identidad del agente, sin llaves de cuenta), válida 6 horas."""
    from datetime import UTC, datetime, timedelta
    from urllib.parse import urlparse

    from azure.storage.blob import BlobSasPermissions, BlobServiceClient, ContainerSasPermissions, generate_blob_sas, generate_container_sas

    if "?" in url:
        return url
    u = urlparse(url)
    account = u.netloc.split(".")[0]
    container, _, blob = u.path.lstrip("/").partition("/")
    now = datetime.now(UTC)
    key = BlobServiceClient(f"https://{u.netloc}", credential=cred).get_user_delegation_key(now - timedelta(minutes=5), now + timedelta(hours=6))
    if write or not blob:
        sas = generate_container_sas(account, container, user_delegation_key=key, expiry=now + timedelta(hours=6),
                                     permission=ContainerSasPermissions(write=True, create=True, list=True, read=True))
    else:
        sas = generate_blob_sas(account, container, blob, user_delegation_key=key, expiry=now + timedelta(hours=6), permission=BlobSasPermissions(read=True))
    return f"{url}?{sas}"
