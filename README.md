# Lexpage v4 [![Tests](https://github.com/AlexandreDecan/lexpage/actions/workflows/ci.yml/badge.svg)](https://github.com/AlexandreDecan/lexpage/actions/workflows/ci.yml)

Bienvenue sur le dépôt *officiel* du Lexpage !

Ce dépôt contient le code source de la v4 du [Lexpage](http://www.lexpage.net).
Il s'agit essentiellement d'un ensemble de petites applications Django ainsi que des templates et les fichiers statiques
associés pour faire tourner le site.

Certains fichiers (avatars, configuration en prod, flatpages, sniffer de la NSA, etc.) ne sont pas présents sur
le dépôt pour des raisons évidentes qu'il ne faut bien entendu pas vous détailler.

La suite de ce README s'organise ainsi :
 - Un démarrage rapide pour faire tourner le site sur votre machine en quelques minutes.
 - Une description rapide de ce que contient le dépôt.
 - Des explications pour pouvoir builder et tester ce qui s'y trouve.
 - Des informations sur la manière de contribuer.

Bonne lecture !


## Démarrage rapide

Le site tourne directement sur votre machine ; PostgreSQL 19 et Redis 8 tournent dans des conteneurs, avec **la même
image PostgreSQL qu'en production et qu'en CI**. Tout passe par un seul script, `scripts/dev.sh`.

### 1. Installer les prérequis (une fois)

| Outil | Rôle | Installation |
| --- | --- | --- |
| Docker (avec `docker compose`) **ou** Podman | PostgreSQL et Redis | Fedora : Podman est déjà installé ; ailleurs : [Docker](https://docs.docker.com/get-docker/) |
| [uv](https://docs.astral.sh/uv/) | Python 3.14 et dépendances (uv télécharge Python lui-même) | `curl -LsSf https://astral.sh/uv/install.sh \| sh` |
| Node.js **26** et npm | CSS, templates JavaScript, bibliothèques | Fedora : `sudo dnf install nodejs26-bin nodejs26-npm-bin` ; ailleurs, le paquet de la distribution s'il est en version 26, sinon [fnm](https://github.com/Schniz/fnm) : `fnm install 26`. Vérifier avec `node --version` |
| Firefox | tests Selenium uniquement | paquet de la distribution |

Le script utilise Docker s'il est présent, sinon Podman (avec `podman-compose` s'il est installé, sinon lancé par uv,
sans installation). Les ports `5432` (PostgreSQL) et `6379` (Redis) doivent être
libres : arrêtez un éventuel PostgreSQL ou Redis déjà installé sur la machine.

### 2. Installer et lancer Lexpage

```sh
git clone https://github.com/AlexandreDecan/lexpage.git
cd lexpage
scripts/dev.sh setup     # dépendances Python et npm, construction du frontend   (une fois)
scripts/dev.sh init      # base de données, données de test, compte administrateur (une fois)
scripts/dev.sh run       # le site, sur http://localhost:8000
```

`init` vous demande un nom d'utilisateur, une adresse e-mail et un mot de passe : c'est le compte avec lequel vous vous
connectez au site et à l'administration ([http://localhost:8000/admin/](http://localhost:8000/admin/)). La base contient
déjà des billets, des discussions, des messages et les pages statiques (édito, aide) de démonstration.

### 3. Lancer les tests

```sh
scripts/dev.sh test      # tests unitaires, avec les mêmes réglages que la CI
scripts/dev.sh selenium  # tests dans le navigateur (Firefox, sans fenêtre)
```

### Au quotidien

- `scripts/dev.sh run` suffit : il redémarre PostgreSQL et Redis si besoin. Les données sont conservées d'une fois sur
  l'autre.
- Après une modification des styles Sass, des templates Nunjucks ou des bibliothèques npm : `npm run build` (ou
  `npm run watch` dans un second terminal). Les modifications Python et des templates Django sont prises en compte
  automatiquement par le serveur.
- `scripts/dev.sh down` arrête PostgreSQL et Redis ; `scripts/dev.sh reset` repart d'une base vide (puis `init`) ;
  `scripts/dev.sh --help` liste toutes les commandes.

En cas de souci, voir [Les problèmes fréquents](#les-problèmes-fréquents-et-leurs-solutions-connues) ; le détail des
commandes est dans [Comment tester localement ?](#comment-tester-localement-).


## Que contient le dépôt ?

Le répertoire */app* contient tout ce qui est propre à Django et au Lexpage :
 - Les répertoires *blog*, *board*, *commons*, *messaging*, *minichat*, *notifications*, *profile* et *slogan*
   contiennent les applications.
 - Les répertoires *media*, *media_pub*, *static*, *static_pub* contiennent les fichiers statiques. *media* et
   *media_pub* ne sont pas utilisés. Le dossier *static_pub* sert à accueillir les fichiers statiques collectés
   automatiquement depuis les sous-répertoires *static* des différentes applications. C'est aussi dans ce dossier
   que sont uploadés les avatars des utilisateurs.
 - Le répertoire *templates* contient les templates globales du site. Les sous-répertoires *templates* des différentes
   applications contiennent les templates spécifiques
   à chaque application.
 - Le fichier *settings_common.py* contient les paramètres de base, quelque soit l'environnement.
 - Le fichier *settings_dev.py* contient les paramètres de développement, et doivent être utilisés en local.
   Il charge automatiquement tout ce qui se trouve dans *settings_common.py*. Il utilise PostgreSQL et Redis, comme
   la production : ceux de *compose.yaml* par défaut, ou ceux indiqués par les variables `POSTGRES_*` et
   `REDIS_LOCATION`. Il sert aussi aux tests (CI et `scripts/dev.sh test`), avec `DJANGO_MINIFY=1` pour minifier
   les fichiers statiques comme en production.
 - Le fichier *settings_production.py* configure la production à partir de variables d'environnement
   (voir `deploy/docs/DEPLOIEMENT.md`). Il ne contient aucun secret.
 - Le fichier *settings_build.py* sert à la construction de l'image Docker (`collectstatic`) et à la vérification des
   migrations en CI : stockage des fichiers statiques de la production, sans secret ni base de données.
 - Le reste est classique pour du Django.

La racine du dépôt contient notamment :
 - *pyproject.toml* décrit les dépendances et les groupes de dépendances.
 - *uv.lock* verrouille les versions utilisées.
 - *compose.yaml* décrit PostgreSQL et Redis pour le développement, dans les mêmes versions qu'en production.
 - *scripts/* contient `dev.sh` (commandes de développement) et les scripts de construction du frontend.


## Build frontend et intégration continue

Node.js 26 et npm construisent les feuilles de style avec Dart Sass et Autoprefixer,
précompilent les templates Nunjucks et copient les bibliothèques depuis `node_modules`.
Les fichiers produits (CSS, `nunjucks.templates.js` et `libs/`) ne sont pas suivis par Git :
ils doivent être générés avant `collectstatic`.

```sh
npm ci
npm run build
```

Le job `frontend` de GitHub Actions publie ces fichiers en artefact. Les jobs `test` et
`selenium` le récupèrent avant `collectstatic` (voir `CONTRIBUTING.md` pour le détail de la CI
et `deploy/docs/README.md` pour le déploiement : rôle de chaque document, référence d'exploitation `DEPLOIEMENT.md`
et runbook de la mise en production de la v4.4.0 `MISE_EN_PRODUCTION.md`).

Les templates Nunjucks sont précompilés via `nunjucks.precompile` dans
`scripts/build-templates.mjs`; seul le runtime slim 3.2.4 est chargé. Les filtres personnalisés
`naturalDay`, `relativeDate`, `time`, `isAfter` et `highlightAnchor` sont enregistrés dans
`app/commons/static/js/nunjucks.filters.js`. Le runtime précède les templates précompilés.
Aucun template n'est compilé à l'exécution.

Les CSS compilés et les autres fichiers produits sont intentionnellement ignorés, afin que
les dépendances et les artefacts compilés ne soient pas committés. `ManifestStaticFilesStorage`
ajoute un hash aux URLs collectées; `MinifyManifestStaticFilesStorage` minifie avant le calcul
du hash. Les paramètres manuels de cache ont donc été supprimés.
Le serveur de développement utilise `MinifyStatic` sans manifeste, car il sert les fichiers
source directement.

Pour ignorer les commits de formatage dans `git blame`, configurez :

```sh
git config blame.ignoreRevsFile .git-blame-ignore-revs
```

## Comment tester localement ?

Cette section détaille ce que fait `scripts/dev.sh` ; les prérequis et le parcours le plus court sont dans le
[Démarrage rapide](#démarrage-rapide). PostgreSQL 19 et Redis 8 sont décrits dans `compose.yaml` ; leur image PostgreSQL
est celle de la production (`deploy/compose.prod.yaml`) et de la CI.

### Première installation

```sh
scripts/dev.sh setup     # uv sync --python 3.14, npm ci, npm run build
scripts/dev.sh init      # démarre PostgreSQL et Redis, migrate, loaddata devel, createsuperuser
```

`init` charge les données de test de `app/fixtures/` (`loaddata devel`) puis crée un compte administrateur, nécessaire
pour se connecter au site et créer d'autres utilisateurs.

### Lancer le site

```sh
scripts/dev.sh run
```

Le site est accessible sur [http://localhost:8000](http://localhost:8000). Le serveur de développement sert les
fichiers statiques depuis leurs répertoires d'origine : pas besoin de `collectstatic`. Après une modification des
templates Nunjucks, des styles Sass ou des bibliothèques npm, relancez `npm run build`, ou laissez `npm run watch`
tourner dans un autre terminal.

### Tests

```sh
scripts/dev.sh test                      # tests unitaires (réglages de la CI : settings_dev, DJANGO_MINIFY=1)
scripts/dev.sh test --parallel           # les arguments sont transmis à « manage.py test »
scripts/dev.sh test blog.tests           # une application ou un module
scripts/dev.sh selenium                  # tests Selenium (Firefox sans interface ; MOZ_HEADLESS=0 pour le voir)
```

Comme la CI, `scripts/dev.sh selenium` teste les fichiers statiques minifiés et collectés (`collectstatic`). Avec
`DJANGO_MINIFY=0 scripts/dev.sh selenium`, le serveur de test sert directement les fichiers sources : une
modification d'un script ou d'une feuille de style (après `npm run build`) est prise en compte sans `collectstatic`.

Django crée et supprime lui-même une base `test_appdb` sur le PostgreSQL de développement. Pour mesurer la couverture :

```sh
scripts/dev.sh up
DJANGO_SETTINGS_MODULE=settings_dev DJANGO_MINIFY=1 uv run coverage run app/manage.py test --parallel
uv run coverage combine && uv run coverage report
```

### Autres commandes

```sh
scripts/dev.sh manage shell              # n'importe quelle commande manage.py (settings_dev)
scripts/dev.sh psql                      # console SQL sur la base de développement
scripts/dev.sh down                      # arrête PostgreSQL et Redis (données conservées)
scripts/dev.sh reset                     # supprime la base de développement (puis « scripts/dev.sh init »)
```

PostgreSQL écoute sur `127.0.0.1:5432` (base `appdb`, utilisateur et mot de passe `postgres`) et Redis sur
`127.0.0.1:6379`. Les variables `POSTGRES_*` et `REDIS_LOCATION` permettent d'utiliser d'autres serveurs (c'est ce que
fait la CI) ; `scripts/dev.sh up` est alors inutile.

### Compiler les ressources frontend

Ce projet utilise [nunjucks](https://mozilla.github.io/nunjucks/) pour générer
des templates javascript dont le rendu est effectué par les clients. Ces
templates sont dans les répertoires 'js_templates' de chaque application.

Les ressources sont construites avec `npm run build` après chaque modification des templates,
des styles Sass ou des bibliothèques. Le fichier précompilé est
`app/commons/static/js/nunjucks.templates.js`.

### Les problèmes fréquents et leurs solutions connues

#### Django retourne une erreur à propos de la base de données

`connection refused` : PostgreSQL ne tourne pas, lancez `scripts/dev.sh up` (`run`, `test` et `manage` le font
d'eux-mêmes). `relation ... does not exist` : la base n'est pas initialisée, lancez `scripts/dev.sh init`. Si le port
5432 ou 6379 est déjà pris par un autre serveur de la machine, arrêtez celui-ci, ou indiquez ses coordonnées avec
`POSTGRES_*` et `REDIS_LOCATION`.


#### Aucune ressource statique ne semble s'afficher correctement

Les CSS, les templates Nunjucks précompilés et les bibliothèques ne sont pas dans Git : construisez-les avec
`npm run build` (ou `scripts/dev.sh setup`). `scripts/dev.sh run` et `test` refusent de démarrer sans eux.


#### L'édito ne s'affiche pas, mais il y a une barre bleue à la place

Une partie du contenu "pratiquement statique" est géré via les *flatpages* de Django.
Il vous faudra créer ces mêmes *flatpages* si vous souhaitez avoir le même rendu (l'édito, la
page "à propos", les aides pour le balisage, etc.).


#### J'ai des erreurs 500 dès que je tente de me logguer

Vous avez créé un compte utilisateur, mais il est possible que ce compte n'ait aucun profil
associé. Dans ce cas, accédez directement à l'administration du site (adresse `/admin/`) et créez
un `Profil` que vous associez à votre compte. Cela devrait résoudre le problème.

#### Il est impossible de s'inscrire sur le site en local

L'inscription utilise reCAPTCHA v2. Les paramètres de développement et de CI emploient les clés
de test officielles de Google ; les validations y sont automatiquement acceptées. `settings_dev`
utilise les clés de test de Google, aucun contournement manuel n'est donc nécessaire en développement.

#### Je n'arrive pas à modifier le style CSS

Ce n'est absolument pas un pré-requis pour pouvoir tester localement le site, mais si vous êtes intéressé
par la modification de la charte graphique du site, le dossier */static/css/* contient ce qu'il vous faut.
Chaque thème a son point d'entrée Sass (*style.scss* pour Lexpage, *style_nowel.scss*, etc.) : il charge les couleurs
du thème, puis *_main.scss* (Bootstrap 5 et les styles communs), puis le fond et les surcharges du thème.
Les éléments partiels communs sont dans le dossier *lexpage*, décomposés en fichiers dont la sémantique est assez facile
à identifier. Le fichier *_variables.scss* règle les variables de Bootstrap 5 pour conserver l'apparence historique
du site (texte en 14 px, gouttières de 30 px, largeurs de conteneur), et *_components.scss* reprend les quelques
composants de Bootstrap 3 que Bootstrap 5 a retirés (`.well`, `.btn-default`, `.btn-xs`, `.dl-horizontal`).
Les sources de Bootstrap 5 sont lues dans `node_modules/bootstrap/scss`.

Pour compiler les styles en Dart Sass puis appliquer Autoprefixer, lancez `npm run build:css`.
`npm run build` compile aussi les templates et copie les bibliothèques npm.

En environnement de développement, le fichier *app/commons/static/css/style.css* sera directement utilisé lorsque le
site est affiché (`DEBUG = True` dans les `settings`).
