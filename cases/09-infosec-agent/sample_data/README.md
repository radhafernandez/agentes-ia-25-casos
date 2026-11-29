# Datos de ejemplo (ficticios)

- `security/alerts/raw/`: hallazgos en el formato nativo de cada fuente: GuardDuty vía EventBridge y Firehose (objetos concatenados), Security Command Center vía Pub/Sub y Cloud Storage, Defender for Cloud (exportación) y FortiGate IPS (JSON Lines, con un título que intenta inyectar instrucciones).
- `security/config/`: inventario de activos con criticidad y exposición, IOC y reglas ATT&CK.
- `security/runbooks/`: tres runbooks del SOC.
- `security/vulns/` y `security/feeds/`: resultado de un escaneo y copias locales de KEV y EPSS para la priorización.
IP, dominios e identificadores son de documentación o ficticios.
