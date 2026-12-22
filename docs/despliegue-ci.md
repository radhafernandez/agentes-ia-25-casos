# Despliegue con GitHub Actions (sin credenciales de larga duración)

Los workflows se autentican con OIDC: GitHub emite un token por ejecución y cada nube lo intercambia por credenciales temporales. No se guardan llaves de acceso en GitHub.

> **Use el nombre de su propio repositorio.** En los comandos de esta página, `<propietario>/<repositorio>` es su fork o su copia (por ejemplo `miempresa/agentes-ia`). Si copia el nombre de otro repositorio, les da a los workflows de ese repositorio permiso para desplegar en su cuenta.

## AWS

1. IAM > Identity providers > Add provider > OpenID Connect: URL `https://token.actions.githubusercontent.com`, audiencia `sts.amazonaws.com`.
2. Cree el rol `gha-agentes-deploy` con esta relación de confianza (limite al repositorio y a la rama o ambiente):
   ```json
   {
     "Effect": "Allow",
     "Principal": { "Federated": "arn:aws:iam::<cuenta>:oidc-provider/token.actions.githubusercontent.com" },
     "Action": "sts:AssumeRoleWithWebIdentity",
     "Condition": {
       "StringEquals": { "token.actions.githubusercontent.com:aud": "sts.amazonaws.com" },
       "StringLike": { "token.actions.githubusercontent.com:sub": "repo:<propietario>/<repositorio>:environment:*" }
     }
   }
   ```
3. Permisos del rol: los necesarios para Terraform del caso (S3, KMS, ECR, IAM limitado a roles con prefijo del caso, Bedrock, BedrockAgentCore, CloudWatch Logs). En producción use un rol por ambiente.
4. En GitHub > Settings > Environments cree `dev`, `staging`, `prod` y agregue la variable `AWS_DEPLOY_ROLE_ARN`. En `prod` exija revisores.

## Google Cloud

```bash
gcloud iam workload-identity-pools create github --location=global
gcloud iam workload-identity-pools providers create-oidc github \
  --location=global --workload-identity-pool=github \
  --issuer-uri=https://token.actions.githubusercontent.com \
  --attribute-mapping=google.subject=assertion.sub,attribute.repository=assertion.repository \
  --attribute-condition="assertion.repository=='<propietario>/<repositorio>'"
gcloud iam service-accounts create gha-agentes-deploy
gcloud iam service-accounts add-iam-policy-binding gha-agentes-deploy@<proyecto>.iam.gserviceaccount.com \
  --role=roles/iam.workloadIdentityUser \
  --member="principalSet://iam.googleapis.com/projects/<numero>/locations/global/workloadIdentityPools/github/attribute.repository/<propietario>/<repositorio>"
```
Otorgue a la cuenta los roles necesarios para Terraform (Vertex AI Admin, Storage Admin, Cloud KMS Admin, Artifact Registry Admin, Service Account Admin y Project IAM Admin limitados al proyecto del ambiente). Variables en GitHub: `GCP_WIF_PROVIDER`, `GCP_DEPLOY_SA`, `GCP_PROJECT_ID`.

## Azure

```bash
az ad app create --display-name gha-agentes-deploy
az ad sp create --id <appId>
az ad app federated-credential create --id <appId> --parameters '{
  "name": "github-dev",
  "issuer": "https://token.actions.githubusercontent.com",
  "subject": "repo:<propietario>/<repositorio>:environment:dev",
  "audiences": ["api://AzureADTokenExchange"]
}'
az role assignment create --assignee <appId> --role Contributor --scope /subscriptions/<sub>
az role assignment create --assignee <appId> --role "User Access Administrator" --scope /subscriptions/<sub> \
  --condition-version 2.0 --condition "<restrinja a los roles que asigna el módulo base>"
```
Variables en GitHub: `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`.

## Variables de cada ambiente

En GitHub > Settings > Environments, cada ambiente (`dev`, `staging`, `prod`) lleva, además de las variables de su nube:

| Variable | Contenido |
| --- | --- |
| `TFVARS` | El contenido completo de `terraform.tfvars` del caso para ese ambiente (sin secretos: los secretos van en el gestor de secretos de la nube) |
| `TF_STATE_BUCKET` | AWS y Google Cloud: bucket del estado remoto de Terraform, con versionado |
| `TF_STATE_RESOURCE_GROUP`, `TF_STATE_STORAGE_ACCOUNT` | Azure: grupo y cuenta de almacenamiento del estado (contenedor `tfstate`, acceso con Entra ID) |
| `AGENT_MODEL_ID`, `AGENT_FAST_MODEL_ID` | Modelos con los que corre el golden set en vivo |
| `GOLDEN_SET_PATH` | Opcional: ruta del golden set real dentro del caso |

El workflow activa el backend remoto solo en CI (escribe un `backend_override.tf`), así que `terraform init` local sigue funcionando sin cambios.

## Flujo de promoción

1. Pull request: `ci.yml` corre pruebas, eval replay, validación de IaC y seguridad.
2. Despliegue: ejecución manual de `deploy.yml` (Actions > Deploy > Run workflow) con el caso, la nube y el ambiente. Primero corre el golden set en vivo contra el modelo real; si no supera los umbrales, el job se detiene **antes** de tocar la infraestructura.
3. Promoción a `staging` y `prod`: el mismo workflow con aprobación del ambiente. En `prod` exija revisores y despliegue el mismo commit que pasó por `staging`.
