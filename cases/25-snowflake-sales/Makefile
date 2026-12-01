# Caso 25: AI Sales Assistant for Snowflake
# Uso: make <objetivo> ENV=dev   (ejecutar desde cases/25-snowflake-sales)

CASE      := snowflake-sales
ENV       ?= dev
ROOT      := ../..
TAG       ?= $(shell git rev-parse --short HEAD 2>/dev/null || echo local)

.PHONY: install test eval eval-live samples local-cycle run-gateway-local snowflake-plan snowflake-deploy feedback-candidates \
        package-scheduler-aws package-gcp \
        build-aws push-aws build-gateway-aws push-gateway-aws build-gateway-gcp build-azure push-azure build-gateway-azure \
        upload-aws upload-gcp upload-azure tf-aws tf-gcp tf-azure cdk-synth bicep-build run-local-aws run-local-azure

install:            ## Instala dependencias de desarrollo
	pip install -e $(ROOT)/platform/agentkit[dev] -e .

test:               ## Pruebas unitarias (sin credenciales)
	pytest -q

eval:               ## Golden set en modo replay (CI)
	python evals/run_eval.py --mode replay

eval-live:          ## Golden set contra el modelo real de AGENT_CLOUD
	python evals/run_eval.py --mode live --golden $${GOLDEN:-evals/golden_set.sample.jsonl}

samples:            ## Regenera los datos ficticios (ventas, cuotas, sell-out, acceso, documentos y asistente.yaml)
	python scripts/make_samples.py

local-cycle:        ## Ciclo completo en local: acceso por rol, verificación, comentarios, compartir, resumen semanal y uso
	rm -rf .data && mkdir -p .data/snow && cp -r sample_data/snow/config .data/snow/
	AGENT_CLOUD=local python scripts/local_cycle.py

run-gateway-local:  ## Gateway local en :8080 con la cuenta simulada (requiere ENTRA_TENANT_ID y ENTRA_AUDIENCE; README, paso 1.5)
	[ -d .data/snow/config ] || (mkdir -p .data/snow && cp -r sample_data/snow/config .data/snow/)
	AGENT_CLOUD=local SNOW_AS_OF=2026-11-30 PYTHONPATH=src gunicorn -w 1 --threads 4 -t 120 -b 127.0.0.1:8080 "snow_agent.serve:create_flask_app()"

# ---------- Snowflake ----------
snowflake-plan:     ## Imprime el SQL que se ejecutaría (sin conectarse)
	python scripts/deploy_snowflake.py --dry-run $(SNOW_ARGS)

snowflake-deploy:   ## Crea o actualiza los objetos (requiere SNOW_ACCOUNT, SNOW_USER y opcionalmente SNOW_ARGS; snowflake/README.md)
	python scripts/deploy_snowflake.py --account $${SNOW_ACCOUNT} --user $${SNOW_USER} $(SNOW_ARGS)

feedback-candidates: ## Respuestas marcadas como incorrectas -> snowflake/semantica/candidatas.yaml (DATA_ROOT con snow/feedback/)
	python scripts/feedback_to_verified.py --data-root $${DATA_ROOT:-.data}

# La configuración va en snow/config/asistente.yaml; la cuenta simulada solo se usa en local.

# ---------- AWS ----------
package-scheduler-aws: ## Empaqueta la Lambda genérica de las tareas programadas
	rm -rf build/scheduler && mkdir -p build/scheduler
	pip install "boto3>=1.40" -t build/scheduler -q
	cp $(ROOT)/platform/scheduler/aws_lambda_invoke.py build/scheduler/

upload-aws:         ## Sube la configuración (requiere BUCKET)
	aws s3 cp sample_data/snow/config/asistente.yaml s3://$${BUCKET}/snow/config/asistente.yaml

build-aws:          ## Imagen ARM64 para AgentCore Runtime
	docker buildx build --platform linux/arm64 -f Dockerfile.aws -t $(CASE):$(TAG) $(ROOT)

push-aws:           ## Publica en ECR (requiere ECR_URL de la salida de Terraform)
	aws ecr get-login-password | docker login --username AWS --password-stdin $${ECR_URL%%/*}
	docker tag $(CASE):$(TAG) $${ECR_URL}:$(TAG) && docker push $${ECR_URL}:$(TAG)

build-gateway-aws:  ## Imagen del gateway para Lambda (ARM64)
	docker buildx build --platform linux/arm64 --provenance=false -f Dockerfile.gateway-lambda -t $(CASE)-gateway:$(TAG) $(ROOT)

push-gateway-aws:   ## Publica en el mismo repositorio de ECR con etiqueta gateway-<tag>
	aws ecr get-login-password | docker login --username AWS --password-stdin $${ECR_URL%%/*}
	docker tag $(CASE)-gateway:$(TAG) $${ECR_URL}:gateway-$(TAG) && docker push $${ECR_URL}:gateway-$(TAG)

run-local-aws:      ## Ejecuta el runtime localmente en :8080
	PYTHONPATH=src python -m snow_agent.runtimes.aws_agentcore

tf-aws: package-scheduler-aws ## Terraform AWS
	cd infra/terraform/aws && terraform init && terraform apply -var env=$(ENV) -var image_tag=$(TAG)

cdk-synth: package-scheduler-aws ## Sintetiza la alternativa CDK
	cd infra/cdk && cdk synth -c env=$(ENV)

# ---------- Google Cloud ----------
package-gcp:        ## Empaqueta el código fuente para Agent Engine
	rm -rf dist/gcp-source && mkdir -p dist/gcp-source
	cp -r src/snow_agent dist/gcp-source/ && cp -r prompts dist/gcp-source/snow_agent/prompts
	mkdir -p dist/gcp-source/snow_agent/snowflake && cp -r snowflake/semantica dist/gcp-source/snow_agent/snowflake/
	cp -r $(ROOT)/platform/agentkit/src/agentkit dist/gcp-source/
	cp requirements-gcp.txt dist/gcp-source/requirements.txt
	tar -czf dist/gcp-source.tar.gz -C dist/gcp-source .

build-gateway-gcp:  ## Imagen del gateway para Cloud Run (requiere AR_REPO de la salida artifact_registry)
	docker build --platform linux/amd64 --build-arg CLOUD=gcp -f Dockerfile.gateway -t $${AR_REPO}/gateway:$(TAG) $(ROOT)
	docker push $${AR_REPO}/gateway:$(TAG)

upload-gcp:         ## Sube la configuración (requiere BUCKET)
	gcloud storage cp sample_data/snow/config/asistente.yaml gs://$${BUCKET}/snow/config/asistente.yaml

tf-gcp: package-gcp ## Terraform Google Cloud (incluye el Reasoning Engine)
	cd infra/terraform/gcp && terraform init && terraform apply -var env=$(ENV)

# ---------- Azure ----------
build-azure:        ## Imagen para hosted agent de Foundry
	docker build --platform linux/amd64 -f Dockerfile.azure -t $(CASE):$(TAG) $(ROOT)

push-azure:         ## Publica en ACR (requiere ACR_NAME)
	az acr login --name $${ACR_NAME}
	docker tag $(CASE):$(TAG) $${ACR_NAME}.azurecr.io/$(CASE):$(TAG) && docker push $${ACR_NAME}.azurecr.io/$(CASE):$(TAG)

build-gateway-azure: ## Imagen del gateway para Container Apps (requiere ACR_NAME)
	az acr login -n $${ACR_NAME}
	docker build --platform linux/amd64 --build-arg CLOUD=azure -f Dockerfile.gateway -t $${ACR_NAME}.azurecr.io/$(CASE)-gateway:$(TAG) $(ROOT)
	docker push $${ACR_NAME}.azurecr.io/$(CASE)-gateway:$(TAG)

upload-azure:       ## Sube la configuración (requiere STORAGE_ACCOUNT y CONTAINER)
	az storage blob upload --auth-mode login --account-name $${STORAGE_ACCOUNT} -c $${CONTAINER} -n snow/config/asistente.yaml -f sample_data/snow/config/asistente.yaml --overwrite

run-local-azure:    ## Ejecuta el hosted agent localmente en :8088
	PYTHONPATH=src python -m snow_agent.runtimes.azure_foundry

tf-azure:           ## Terraform Azure
	cd infra/terraform/azure && terraform init && terraform apply -var env=$(ENV)

bicep-build:        ## Valida la alternativa Bicep
	az bicep build --file infra/bicep/main.bicep
