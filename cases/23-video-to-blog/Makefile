# Caso 23: Video to Blog Post Generator
# Uso: make <objetivo> ENV=dev   (ejecutar desde cases/23-video-to-blog)

CASE      := video-to-blog
ENV       ?= dev
ROOT      := ../..
TAG       ?= $(shell git rev-parse --short HEAD 2>/dev/null || echo local)

.PHONY: install test eval eval-live samples local-cycle package-scheduler-aws upload-aws upload-gcp upload-azure package-gcp build-aws push-aws build-azure push-azure \
        tf-aws tf-gcp tf-azure cdk-synth bicep-build run-local-aws run-local-azure

install:            ## Instala dependencias de desarrollo
	pip install -e $(ROOT)/platform/agentkit[dev] -e .

test:               ## Pruebas unitarias (sin credenciales)
	pytest -q

eval:               ## Golden set en modo replay (CI)
	python evals/run_eval.py --mode replay

eval-live:          ## Golden set contra el modelo real de AGENT_CLOUD
	python evals/run_eval.py --mode live --golden $${GOLDEN:-evals/golden_set.sample.jsonl}

samples:            ## Regenera los datos de ejemplo (metadatos, salidas de transcripción de las tres nubes, configuración)
	python scripts/make_samples.py

local-cycle:        ## Ciclo completo en local: video sintético, transcripción grabada, borrador, invitada y aprobación
	rm -rf .data && mkdir -p .data && cp -r sample_data/video .data/video && rm -rf .data/video/raw/gcp .data/video/raw/azure
	AGENT_CLOUD=local python scripts/local_cycle.py

# Subir un episodio: el video y su <id>.json (derechos y autorizaciones) a video/inbox/ (VIDEO=ruta ID=ep49)
# ---------- AWS ----------
package-scheduler-aws: ## Empaqueta la Lambda genérica de las tareas programadas
	rm -rf build/scheduler && mkdir -p build/scheduler
	pip install "boto3>=1.40" -t build/scheduler -q
	cp $(ROOT)/platform/scheduler/aws_lambda_invoke.py build/scheduler/

upload-aws:         ## Sube configuración y un episodio (requiere BUCKET, VIDEO e ID)
	aws s3 cp sample_data/video/config s3://$${BUCKET}/video/config --recursive
	aws s3 cp $${VIDEO} s3://$${BUCKET}/video/inbox/$$(basename $${VIDEO}) && aws s3 cp $${ID}.json s3://$${BUCKET}/video/inbox/$${ID}.json

build-aws:          ## Imagen ARM64 para AgentCore Runtime
	docker buildx build --platform linux/arm64 -f Dockerfile.aws -t $(CASE):$(TAG) $(ROOT)

push-aws:           ## Publica en ECR (requiere ECR_URL de la salida de Terraform)
	aws ecr get-login-password | docker login --username AWS --password-stdin $${ECR_URL%%/*}
	docker tag $(CASE):$(TAG) $${ECR_URL}:$(TAG) && docker push $${ECR_URL}:$(TAG)

run-local-aws:      ## Ejecuta el runtime localmente en :8080
	PYTHONPATH=src python -m video_agent.runtimes.aws_agentcore

tf-aws:             ## Terraform AWS
	cd infra/terraform/aws && terraform init && terraform apply -var env=$(ENV) -var image_tag=$(TAG)

cdk-synth:          ## Sintetiza la alternativa CDK
	cd infra/cdk && cdk synth -c env=$(ENV)

# ---------- Google Cloud ----------
package-gcp:        ## Empaqueta el código fuente para Agent Engine
	rm -rf dist/gcp-source && mkdir -p dist/gcp-source
	cp -r src/video_agent dist/gcp-source/ && cp -r prompts dist/gcp-source/video_agent/prompts
	cp -r $(ROOT)/platform/agentkit/src/agentkit dist/gcp-source/
	cp requirements-gcp.txt dist/gcp-source/requirements.txt
	tar -czf dist/gcp-source.tar.gz -C dist/gcp-source .

upload-gcp:         ## Sube configuración y un episodio (requiere BUCKET, VIDEO e ID)
	gcloud storage cp -r sample_data/video/config gs://$${BUCKET}/video/
	gcloud storage cp $${VIDEO} $${ID}.json gs://$${BUCKET}/video/inbox/

tf-gcp: package-gcp ## Terraform Google Cloud (incluye el Reasoning Engine)
	cd infra/terraform/gcp && terraform init && terraform apply -var env=$(ENV)

# ---------- Azure ----------
build-azure:        ## Imagen para hosted agent de Foundry
	docker build --platform linux/amd64 -f Dockerfile.azure -t $(CASE):$(TAG) $(ROOT)

push-azure:         ## Publica en ACR (requiere ACR_NAME)
	az acr login --name $${ACR_NAME}
	docker tag $(CASE):$(TAG) $${ACR_NAME}.azurecr.io/$(CASE):$(TAG) && docker push $${ACR_NAME}.azurecr.io/$(CASE):$(TAG)

run-local-azure:    ## Ejecuta el hosted agent localmente en :8088
	PYTHONPATH=src python -m video_agent.runtimes.azure_foundry

upload-azure:       ## Sube configuración y un episodio (requiere STORAGE_ACCOUNT, CONTAINER, VIDEO e ID)
	az storage blob upload-batch --account-name $${STORAGE_ACCOUNT} -d $${CONTAINER} --destination-path video/config -s sample_data/video/config --auth-mode login --overwrite
	az storage blob upload --account-name $${STORAGE_ACCOUNT} -c $${CONTAINER} -n video/inbox/$$(basename $${VIDEO}) -f $${VIDEO} --auth-mode login --overwrite
	az storage blob upload --account-name $${STORAGE_ACCOUNT} -c $${CONTAINER} -n video/inbox/$${ID}.json -f $${ID}.json --auth-mode login --overwrite

tf-azure:           ## Terraform Azure
	cd infra/terraform/azure && terraform init && terraform apply -var env=$(ENV)

bicep-build:        ## Valida la alternativa Bicep
	az bicep build --file infra/bicep/main.bicep
