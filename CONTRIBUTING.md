# Contribuer à Lexpage

Merci de votre intérêt ! Le [README](README.md) explique comment lancer le site et les tests en local.

## Flux de travail

- Travaillez sur une branche dédiée et ouvrez une Pull Request.
  Tant que la modernisation est en cours, les PR visent `update/modernisation`, jamais `master` directement.
- Avant de pousser : `uv run ruff check`, `uv run ruff format --check`, `uv run python app/manage.py test --settings=settings_dev`
  (après `npm run build`) et, si possible, `pre-commit run --all-files`.
- Renseignez le modèle de PR : tests, migrations, impact sur `settings_production` et sur les variables d'environnement.

## Intégration continue

`.github/workflows/ci.yml` s'exécute sur chaque push vers `master` et `update/**`, et sur chaque PR :

| Job | Rôle |
| --- | --- |
| `lint` | ruff, pre-commit, migrations à jour, `check`, actionlint |
| `frontend` | `npm ci`, `npm run build`, `npm audit --audit-level=high`, artefact des assets |
| `test (3.14, 5.2)` | tests unitaires avec couverture (versions verrouillées par `uv.lock`) |
| `test (3.14, 6.x)`, `test (3.15, 5.2)`, `test (3.14, 5.2, postgres 19)` | entrées **expérimentales** (`continue-on-error`) : informatives, non bloquantes |
| `selenium` | tests Selenium avec Firefox ESR |
| `docker` | construit l'image `prod` et lance un smoke test (migrations, HTTP 200, statique haché) |

`codeql.yml` (analyse de code), `audit.yml` (audit hebdomadaire des dépendances, ouvre une issue en cas d'échec) et
Dependabot (`.github/dependabot.yml`) complètent le dispositif. `rehearse-migration.yml` répète la migration de la
production (voir [docs/MISE_EN_PRODUCTION.md](docs/MISE_EN_PRODUCTION.md)) ; il se lance sur les PR qui touchent
`deploy/`, les migrations ou ses propres fichiers. Il n'y a **aucun déploiement automatique** : le mainteneur met à jour
le serveur à la main avec `deploy/update.sh`, décrit dans [docs/DEPLOIEMENT.md](docs/DEPLOIEMENT.md).

## Protections de branche recommandées

À configurer dans *Settings > Branches* (ou *Rules*) pour `master` et `update/modernisation` :

- Pull Request obligatoire avant fusion (au moins une approbation) ;
- checks requis : `lint`, `frontend`, `test (3.14, 5.2)`, `selenium`, `docker` ;
- branche à jour avant fusion (*Require branches to be up to date*) ;
- pas de push forcé, pas de suppression de la branche ;
- pour les tags `v*` (les versions déployées sur le serveur) : restreindre leur création aux mainteneurs.

## Monter la version de Python ou de Node

Dependabot ignore volontairement les versions majeures de Django, Node et Python (et mineures de Python) : ces montées
se font à la main, **dans une seule PR qui modifie tous les fichiers concernés**.

Python (par exemple 3.14 vers 3.15) :
- `pyproject.toml` : `requires-python`, `[tool.ruff] target-version`, puis `uv lock` pour régénérer `uv.lock` ;
- `Dockerfile` : `ARG PYTHON_VERSION` ;
- `.github/workflows/ci.yml` : `container: python:<version>-trixie` (jobs `selenium`) et entrées de la matrice `test` ;
- `.github/actions/setup-python-env/action.yml` : valeur par défaut de `python-version` ;
- `.github/workflows/audit.yml` : `python-version` ;
- `README.md` : version annoncée.

Node (par exemple 26 vers 27) :
- `package.json` : `engines.node`, puis `npm install` pour régénérer `package-lock.json` ;
- `Dockerfile` : `ARG NODE_MAJOR` ;
- `compose.yaml` : image `node:<version>-trixie-slim` du service `assets` ;
- `.github/workflows/ci.yml` et `audit.yml` : `node-version` ;
- `README.md` : version annoncée.

Debian (trixie vers la suivante) : `Dockerfile` (`ARG DEBIAN_RELEASE`), `compose.yaml` et les images
`python:<version>-<debian>` de la CI.

Django : changer la contrainte dans `pyproject.toml`, `uv lock`, et vérifier d'abord l'entrée expérimentale de la CI.
