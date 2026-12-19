## Description

<!-- Que change cette PR, et pourquoi ? -->

## Tests

- [ ] `npm run build` exécuté (requis avant les tests : les assets frontend ne sont pas dans Git)
- [ ] `scripts/dev.sh test` (PostgreSQL 19 et Redis de `compose.yaml`)
- [ ] `uv run ruff check` et `uv run ruff format --check`
- [ ] Nouveaux tests ajoutés ou justification de leur absence :

## Migrations

- [ ] Aucune migration
- [ ] Migration(s) ajoutée(s) — réversible(s) ? Compatible(s) avec l'ancien code pendant le déploiement ?

## Impact sur la production

- [ ] Aucun impact sur `settings_production` ni sur les variables d'environnement
- [ ] Nouvelle variable d'environnement ou nouveau réglage (documenté dans `deploy/docs/DEPLOIEMENT.md`) :
- [ ] Changement du `Dockerfile`, de `deploy/compose.prod.yaml` ou des scripts `deploy/*.sh`
