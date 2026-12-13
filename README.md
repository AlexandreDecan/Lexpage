# Lexpage v4 [![Tests](https://github.com/AlexandreDecan/lexpage/actions/workflows/ci.yml/badge.svg)](https://github.com/AlexandreDecan/lexpage/actions/workflows/ci.yml)

Bienvenue sur le dépôt *officiel* du Lexpage !

Ce dépôt contient le code source de la v4 du [Lexpage](http://www.lexpage.net).
Il s'agit essentiellement d'un ensemble de petites applications Django ainsi que des templates et les fichiers statiques
associés pour faire tourner le site.

Certains fichiers (avatars, configuration en prod, flatpages, sniffer de la NSA, etc.) ne sont pas présents sur
le dépôt pour des raisons évidentes qu'il ne faut bien entendu pas vous détailler.

La suite de ce README s'organise ainsi :
 - Une description rapide de ce que contient le dépôt.
 - Des explications pour pouvoir builder et tester ce qui s'y trouve.
 - Des informations sur la manière de contribuer.

Bonne lecture !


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
   Il charge automatiquement tout ce qui se trouve dans *settings_common.py*.
 - Le fichier *settings_ci.py* contient les paramètres de l'intégration continue.
 - Le fichier *settings_docker.py* configure l'environnement Docker de développement.
 - Le fichier *settings_production.py* configure la production à partir de variables d'environnement
   (voir `docs/DEPLOIEMENT.md`). Il ne contient aucun secret.
 - Le reste est classique pour du Django.

La racine du dépôt contient notamment :
 - *pyproject.toml* décrit les dépendances et les groupes de dépendances.
 - *uv.lock* verrouille les versions utilisées.
 - *scripts/* contient les scripts de construction du frontend.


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
et `docs/DEPLOIEMENT.md` pour le déploiement ; la mise en production de la v4.4.0 est décrite dans
`docs/MISE_EN_PRODUCTION.md`).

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

Tester localement le site se fait de manière assez simple, pour peu que vous sachiez suivre une documentation :-)

### Démarrer avec Docker

Depuis la racine du dépôt, lancez les services :

```sh
docker compose up --build
```

Dans un autre terminal, initialisez la base de données et les données de développement :

```sh
docker compose exec web uv run python app/manage.py migrate --settings=settings_docker
docker compose exec web uv run python app/manage.py loaddata devel --settings=settings_docker
docker compose exec web uv run python app/manage.py createsuperuser --settings=settings_docker
```

Le site est accessible sur [http://localhost:8000](http://localhost:8000). Les ressources CSS sont
reconstruites et servies directement par le serveur de développement.

### Installer les dépendances

Lexpage nécessite Python 3.14. Depuis la racine du dépôt, `uv` crée l'environnement
virtuel et installe les dépendances verrouillées. Les ressources frontend doivent aussi
être construites avec Node.js 26 avant la collecte des fichiers statiques :

```sh
uv sync
npm ci
npm run build
```

Vous pouvez utiliser le serveur de développement de Django pour tester le site:
`uv run python app/manage.py runserver --settings=settings_dev`

### Tests

Construisez d'abord les ressources frontend avec `npm ci` puis `npm run build`, avant de lancer les tests.
Dans un terminal local, sélectionnez les paramètres de développement (la CI configure `settings_ci`) :

```sh
export DJANGO_SETTINGS_MODULE=settings_dev
```

Les tests unitaires s'exécutent avec :

```sh
uv run python app/manage.py test
```

Les tests Selenium nécessitent Firefox et se lancent avec :

```sh
SELENIUM_WEBDRIVER=selenium.webdriver.firefox.webdriver.WebDriver MOZ_HEADLESS=1 uv run python app/manage.py test -p 'tests_selenium*.py'
```

Pour mesurer et afficher la couverture :

```sh
uv run coverage run app/manage.py test --parallel
uv run coverage combine
uv run coverage report
```

### Configurer et utiliser Django pour servir Lexpage

Avant de pouvoir tester le site, il y a quelques opérations à faire :

#### Mettre en place la base de données

Par défaut, la configuration de développement travaille avec SQLite. En production, nous tournons avec Postgresql.
Si vous n'aimez pas SQLite ou que vous voulez utiliser autre chose, pensez à adapter le fichier de configuration.
Dans tous les cas, si c'est la première fois que vous lancez le site, il faudra créer la base de données :
`uv run python app/manage.py migrate --settings=settings_dev`

Cette commande va simplement exécuter les requêtes nécessaires à la création des tables.
Si vous avez déjà une base de données pré-remplies, elle devrait normalement (et sous réserve de toute bonne volonté
de la part de l'ORM) être mise à jour automatiquement. Croisez les doigts pour vos données.

A ce stade, une base va être créée et contiendra les différents modèles. La base est globalement vide.
Des données de test sont fournies dans le répertoire `app/fixtures/`.
Vous pouvez notamment charger ces données automatiquement dans la base de données via :
`uv run python app/manage.py loaddata devel --settings=settings_dev`

Si vous ne souhaitez pas utiliser ces données, mais que vous voulez tester l'authentification et ces machins-là sur
le site, il vous faudra au moins un compte administrateur. Utilisez donc Django pour ça :
`uv run python app/manage.py createsuperuser --settings=settings_dev`
Cette commande va vous permettre de créer un compte administrateur, étape indispensable pour pouvoir vous logguer et,
si nécessaire, créer d'autres utilisateurs, et ainsi de suite.

#### Mettre en place les fichiers statiques

Enfin, afin que le site puisse fournir les fichiers statiques nécessaires à son affichage et à son fonctionnement,
il convient d'indiquer à Django de collecter ces fichiers statiques depuis les différentes applications qui sont
utilisées, et de les réunir dans un répertoire qui sert à... regrouper les fichiers statiques. Magie !
La commande `uv run python app/manage.py collectstatic --settings=settings_dev` fera cela pour vous.

Bien entendu, c'est une commande à répéter à chaque fois que vous faites des modifications dans les fichiers statiques.
Fastidieux ? Pas tellement : si vous utilisez le serveur de développement de Django (le truc que vous avez lancé
avec `uv run python app/manage.py runserver`), vous n'aurez pas à vous en soucier : le serveur de développement de Django
est prévu pour aller rechercher les fichiers statiques directement dans leur répertoire d'origine.

### Compiler les ressources frontend

Ce projet utilise [nunjucks](https://mozilla.github.io/nunjucks/) pour générer
des templates javascript dont le rendu est effectué par les clients. Ces
templates sont dans les répertoires 'js_templates' de chaque application.

Les ressources sont construites avec `npm run build` après chaque modification des templates,
des styles Sass ou des bibliothèques. Le fichier précompilé est
`app/commons/static/js/nunjucks.templates.js`.

### Les problèmes fréquents et leurs solutions connues

#### Django retourne une erreur à propos de la base de données

Pensez à créer la base de données localement si ce n'est pas encore fait,
via `uv run python app/manage.py migrate --settings=settings_dev`

N'oubliez pas de vous créer un superuser pour accéder au site via `uv run python app/manage.py createsuperuser --settings=settings_dev`


#### Aucune ressource statique ne semble s'afficher correctement

Les fichiers statiques doivent être collectés et placés dans le répertoire *static_pub/*.
Django peut le faire pour vous : `uv run python app/manage.py collectstatic --settings=settings_dev`.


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
En particulier, il contient le point d'entrée Sass dans le fichier *style.scss*.
Les éléments partiels sont dans le dossier *lexpage* (ceux de Bootstrap sont, naturellement, dans le dossier *bootstrap*).
Les éléments partiels sont décomposés en plusieurs fichiers dont la sémantique est assez facile à identifier.
En particulier, le fichier *_variables.scss* contient les variables du thème. Les sources
Bootstrap 3.4.1 viennent de `bootstrap-sass` dans `node_modules`; les surcharges Lexpage restent
dans `lexpage/` et les répertoires propres à chaque thème.

Pour compiler les styles en Dart Sass puis appliquer Autoprefixer, lancez `npm run build:css`.
`npm run build` compile aussi les templates et copie les bibliothèques npm.

En environnement de développement, le fichier *app/commons/static/css/style.css* sera directement utilisé lorsque le
site est affiché (`DEBUG = True` dans les `settings`).
