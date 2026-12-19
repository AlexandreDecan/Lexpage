# Déploiement de Lexpage (image Docker construite sur le serveur)

Le déploiement est **manuel** : il n'y a ni déploiement automatique depuis GitHub, ni registre d'images, ni secret
GitHub. À chaque version, le mainteneur se connecte au serveur, met à jour un clone du dépôt (`git checkout vX.Y.Z`)
et lance **un seul script**, `deploy/update.sh`. Ce script sauvegarde la base, construit l'image `prod` du `Dockerfile`
en local (les assets frontend, `collectstatic` et `DJANGO_SETTINGS_MODULE=settings_production` sont intégrés à
l'image : le serveur n'a besoin ni de Node ni de Python), applique les migrations, démarre les conteneurs et vérifie
que le site répond. PostgreSQL tourne lui aussi dans un conteneur, avec **la même image qu'en développement et en CI**
(`postgres:19`). Voir aussi le runbook de la première mise en production :
[MISE_EN_PRODUCTION.md](MISE_EN_PRODUCTION.md).

> Tous les noms d'hôte, chemins et valeurs ci-dessous sont des **placeholders**. Les vraies valeurs vont dans les
> fichiers du serveur (`lexpage.env`, `.env`), jamais dans le dépôt.

## Vue d'ensemble

```
serveur
├── nginx (HTTPS, statiques)  ──►  127.0.0.1:8000  ──►  conteneur « web » (gunicorn)  ──►  conteneur « db » (PostgreSQL 19)
│                                                         └──►  conteneur « redis »
├── volume Docker lexpage_pgdata  (données de PostgreSQL)
├── timers systemd (deploy/systemd)  : sauvegarde quotidienne, clean, send_by_mail, publish_next_post
└── /srv/lexpage/repo  (clone Git)  +  fichiers locaux ignorés par Git : lexpage.env, .env, static_pub/, media_pub/, backups/
```

Services de `deploy/compose.prod.yaml` : `static-sync` (copie additive des statiques de l'image vers l'hôte, puis
s'arrête), `web` (gunicorn, port local 8000), `db` (`postgres:19`, données dans le volume `pgdata`, **aucun port publié**
sur l'hôte) et `redis:7`.

## Prérequis serveur

- **Docker CE** (dépôt officiel Docker, pas Podman) avec le plugin `docker compose` (BuildKit est inclus), `curl` et
  `git`. Sur CentOS Stream / Fedora Server (famille RHEL, `dnf`), Podman est souvent installé : ne pas installer
  `podman-docker` (il fournit une fausse commande `docker`) ; les commandes sont dans
  [MISE_EN_PRODUCTION.md](MISE_EN_PRODUCTION.md#3-réinstallation-et-installation-de-la-pile). Debian et Ubuntu restent
  possibles (dépôt apt de Docker).
- Un utilisateur de déploiement membre du groupe `docker`.
- Un accès réseau sortant vers Docker Hub (images de base, `redis`, `postgres`) et vers les dépôts de paquets de
  l'image (npm, PyPI) lors du build.
- Sous SELinux (CentOS, Fedora, RHEL) et `firewalld` : voir plus bas (« SELinux et firewalld »).
- Un reverse proxy qui termine HTTPS (voir plus bas).
- **Ni serveur ni client PostgreSQL sur l'hôte** : PostgreSQL est le service `db`, et `pg_dump`, `pg_restore` et `psql`
  s'exécutent dans son conteneur (`docker compose exec db ...`).

## PostgreSQL : le service `db`

PostgreSQL est le service `db` de `compose.prod.yaml` : image `postgres:19` (`LEXPAGE_PG_IMAGE`), **la même qu'en
développement** (`compose.yaml`) **et qu'en CI**. Le conteneur `web` le joint par son nom de service
(`POSTGRES_HOST=db`) sur le réseau du compose ; son port n'est **pas publié** sur l'hôte : aucun pare-feu,
`pg_hba.conf` ou `listen_addresses` à configurer.

- **Création** : au **premier** démarrage, sur un volume vide, l'image initialise le cluster (UTF8, sommes de contrôle
  des pages, mots de passe en SCRAM) et crée la base `POSTGRES_DB` et le rôle `POSTGRES_USER` avec le mot de passe
  `POSTGRES_PASSWORD`, lus dans `lexpage.env` comme pour l'application. Ce rôle est superutilisateur de **ce cluster
  dédié**, qui ne contient que Lexpage et n'est joignable que par les conteneurs du compose.
- **Données** : volume Docker nommé `lexpage_pgdata`, monté sur `/var/lib/postgresql` (les données sont dans le
  sous-répertoire `19/docker`). Il survit à `docker compose down`, aux mises à jour et aux redémarrages, mais **pas à
  `docker compose down -v`** : ne **jamais** utiliser `-v` avec `compose.prod.yaml`.
- **Changer le mot de passe** : modifier `POSTGRES_PASSWORD` dans `lexpage.env` ne suffit pas (il ne sert qu'à la
  création). Changer d'abord le mot de passe du rôle, puis `lexpage.env`, puis relancer `deploy/update.sh` :
  ```sh
  cd /srv/lexpage/repo/deploy && export LEXPAGE_IMAGE="$(cut -d' ' -f1 .current-image)"
  docker compose -f compose.prod.yaml exec db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "\\password $POSTGRES_USER"'
  ```
- **Versions correctives** (19.x) : `deploy/update.sh` met à jour l'image `postgres:19` à chaque déploiement et recrée le
  conteneur ; les données restent dans le volume.
- **Console SQL** : `docker compose -f compose.prod.yaml exec db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'`
  (avec `LEXPAGE_IMAGE` exporté comme ci-dessus).

### Changer de version majeure de PostgreSQL

Une nouvelle version majeure (par exemple `postgres:20`) cherche ses données dans un **autre** sous-répertoire du volume
(`20/docker`) : elle démarrerait sur une base **vide**. `deploy/update.sh` le détecte et s'arrête (base sans table
`django_migrations` alors qu'une version est déployée), mais la migration des données se fait à la main, par sauvegarde
et restauration, dans une fenêtre de maintenance :

1. Mettre à jour le dépôt (version de Lexpage dont `compose.yaml`, `compose.prod.yaml` et la CI passent à la nouvelle
   majeure, voir `CONTRIBUTING.md`), ou fixer `LEXPAGE_PG_IMAGE=docker.io/library/postgres:20` dans `deploy/.env`.
2. Sauvegarder avec l'**ancienne** version, encore en service, puis arrêter l'application :
   ```sh
   cd /srv/lexpage/repo/deploy && export LEXPAGE_IMAGE="$(cut -d' ' -f1 .current-image)"
   LEXPAGE_PG_IMAGE=docker.io/library/postgres:19 ./backup.sh               # affiche le chemin de la sauvegarde
   docker compose -f compose.prod.yaml stop web
   ```
3. Démarrer la nouvelle version (le cluster `20/docker` est créé, avec la base et le rôle de `lexpage.env`) et y
   restaurer la sauvegarde :
   ```sh
   docker compose -f compose.prod.yaml up -d --wait db
   docker compose -f compose.prod.yaml exec -T db sh -c \
     'exec pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner --no-acl --exit-on-error' < backups/lexpage-<horodatage>.dump
   ```
4. `deploy/update.sh`, puis les vérifications habituelles. Les anciennes données restent dans le sous-répertoire
   `19/docker` du volume tant qu'on ne les supprime pas
   (`docker compose -f compose.prod.yaml exec db rm -rf /var/lib/postgresql/19`), ce qui permet de revenir en arrière
   en remettant `postgres:19`.

### SELinux et firewalld (CentOS Stream, Fedora Server)

À valider sur le serveur réel (ni la CI ni la répétition ne tournent sous SELinux ni `firewalld`) :

- **`firewalld`** : ouvrir `ssh`, `http`, `https` (`firewall-cmd --permanent --add-service=...`), rien d'autre :
  PostgreSQL et Redis ne publient aucun port, et gunicorn n'écoute que sur `127.0.0.1`. Docker et firewalld
  interagissent (règles écrites par Docker, zone `docker`) : après un changement de pare-feu, vérifier que les
  conteneurs sortent toujours sur le réseau, au besoin `systemctl restart docker`.
- **Montages `:z`** : les trois montages de répertoires de l'hôte de `compose.prod.yaml` portent l'option `:z`
  (étiquette SELinux partagée `container_file_t`, pour que les conteneurs puissent y écrire) ; elle est sans effet sans
  SELinux. Le volume nommé `pgdata` est étiqueté par Docker lui-même. Le démon Docker doit avoir le support SELinux actif (`docker info --format '{{.SecurityOptions}}'` contient
  `name=selinux`, sinon `"selinux-enabled": true` dans `/etc/docker/daemon.json`).
- **Reverse proxy** : nginx (`httpd_t`) doit pouvoir se connecter à gunicorn (`setsebool -P httpd_can_network_connect 1`)
  et **lire** les statiques et les avatars étiquetés `container_file_t` : module local généré avec `audit2allow` après
  un essai, ou statiques servis par un conteneur nginx/Caddy qui partage les volumes. Voir
  [MISE_EN_PRODUCTION.md](MISE_EN_PRODUCTION.md#3-réinstallation-et-installation-de-la-pile) (étape 3.6).

### Diagnostic : `deploy/check.sh`

Quand une sauvegarde ou une mise à jour échoue, et après un redémarrage de la machine, **`deploy/check.sh`** vérifie en
une fois, sans rien modifier, avec des messages `[ OK ]`, `[AVERT.]`, `[ÉCHEC]` et une indication de la cause probable :

1. **le service `db`** : conteneur démarré et healthcheck, image ;
2. **la base** : version du serveur, base et rôle de `lexpage.env`, encodage UTF8, mot de passe stocké en SCRAM, taille ;
3. **l'exposition** : le conteneur `db` ne publie aucun port sur l'hôte ;
4. **Redis** répond ;
5. **la connexion de l'application** : `manage.py check --database default` puis une connexion Django, dans l'image
   courante (`--image <image>` pour en tester une autre, ou avant le premier déploiement).

```sh
deploy/check.sh                  # code de sortie 1 s'il y a au moins un [ÉCHEC]
```

Le script n'affiche jamais le mot de passe.

## Premier déploiement

1. Cloner le dépôt et se placer sur la version à déployer :
   ```sh
   git clone https://github.com/AlexandreDecan/lexpage.git /srv/lexpage/repo
   cd /srv/lexpage/repo && git checkout v4.4.0
   ```
2. Créer les répertoires de données. L'utilisateur de l'image (`appuser`, UID `10001`) doit pouvoir y écrire ; les
   avatars envoyés par les utilisateurs sont stockés dans `static_pub/images/avatars`, qui est monté dans le conteneur :
   ```sh
   cd deploy
   install -d -o 10001 -g 10001 static_pub static_pub/images static_pub/images/avatars media_pub
   install -d -m 700 backups
   ```
   Si l'ancien site avait des avatars, les restaurer dans `static_pub/images/avatars/` (voir le runbook). Sous SELinux,
   les étiquettes sont posées par Docker au démarrage (`:z`).
3. Créer `deploy/lexpage.env` à partir du modèle versionné (il ne contient que des valeurs factices et chaque variable y
   est commentée), en droits `600` :
   ```sh
   cp deploy/lexpage.env.example deploy/lexpage.env && chmod 600 deploy/lexpage.env
   ```
   puis remplacer toutes les valeurs `CHANGE_ME...` et adapter le reste (tableau ci-dessous). `ANALYTICS=false` y figure.
4. Facultatif : `deploy/.env` pour les réglages du serveur (voir plus bas) : `cp deploy/env.example deploy/.env`.
5. Configurer le reverse proxy et le certificat.
6. Vérifier sans rien modifier, puis lancer : `deploy/update.sh --dry-run`, puis `deploy/update.sh` (qui crée la base
   au premier démarrage du service `db`), puis `deploy/check.sh`. Pour reprendre les données de l'ancien site, les
   restaurer **avant** `deploy/update.sh` (runbook, section 4).
   Au premier déploiement il n'y a **pas d'image précédente** : en cas d'échec, il n'y a pas de retour automatique ;
   corriger la cause et relancer le script.
7. Augmenter `DJANGO_SECURE_HSTS_SECONDS` progressivement une fois HTTPS validé.

`lexpage.env`, `.env`, `static_pub/`, `media_pub/`, `backups/` et les fichiers d'état (`.current-image`,
`.previous-image`) sont dans `deploy/` mais **ignorés par Git** (`.gitignore`) : ils ne bloquent pas `git checkout`.
On peut aussi les placer ailleurs (voir `.env`).

## Mettre à jour (chaque version)

```sh
cd /srv/lexpage/repo
git fetch --tags
git checkout v4.4.1          # le tag de la version à déployer
deploy/update.sh             # confirmation demandée ; --yes pour s'en passer
```

`deploy/update.sh` enchaîne :

1. **Vérifications** : Docker et `docker compose` disponibles, `lexpage.env` présent avec les droits `600`, arbre Git
   propre, répertoire des avatars présent. Il affiche la version à déployer (`git describe`), la version actuellement
   déployée, les commits et les migrations nouvelles, puis demande confirmation.
2. **PostgreSQL et Redis** : démarrés s'ils ne tournent pas, et attendus jusqu'à leur healthcheck. **Garde-fou** : si
   une version est déjà déployée mais que la base est vide (volume perdu, version majeure changée), le script
   s'arrête sans rien modifier.
3. **Sauvegarde** `pg_dump -Fc` horodatée dans `backups/` (`deploy/backup.sh`), contrôlée par `pg_restore --list`.
4. **Construction** de l'image locale `lexpage:<commit>` (`docker compose build`, cible `prod`), et mise à jour des
   images `postgres:19` et `redis:7` (versions correctives).
5. **Migrations** : `migrate -v 2` dans un conteneur éphémère (la durée de chaque migration est affichée).
6. **Démarrage** : copie des statiques (`static-sync`) puis `up -d`.
7. **Smoke test** : `/` répond 200, les archives de blog du mois répondent 200, et le `css/style.css` haché listé dans
   `staticfiles.json` existe dans le répertoire des statiques.
8. Si le démarrage ou le smoke test échoue, l'image précédente (`.previous-image`) est relancée **sans reconstruction**.
   Les migrations déjà appliquées ne sont pas annulées.

Options : `--dry-run` (vérifie et affiche le plan, ne modifie rien), `--yes`, `--skip-backup` (**déconseillé**),
`--rollback`, `--help`. Le script est idempotent : le relancer sur le même commit reconstruit depuis le cache, rejoue des
migrations déjà appliquées (sans effet) et redémarre proprement. Seules l'image courante et la précédente sont conservées.

## Retour arrière

- **`deploy/update.sh --rollback`** relance l'image précédente **sans rebuild** (puis smoke test). Une seconde
  exécution revient en avant. Les migrations ne sont **pas** annulées.
- Si l'ancien code est incompatible avec la base déjà migrée, restaurer d'abord la sauvegarde horodatée de `backups/` :
  ```sh
  cd /srv/lexpage/repo/deploy
  export LEXPAGE_IMAGE="$(cut -d' ' -f1 .current-image)"      # exigée par compose pour tout le fichier
  docker compose -f compose.prod.yaml stop web
  docker compose -f compose.prod.yaml exec -T db sh -c \
    'exec pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner --no-acl' < backups/lexpage-<horodatage>.dump
  ```
  `pg_restore` s'exécute dans le conteneur `db`, le dump arrivant sur l'entrée standard ; puis
  `deploy/update.sh --rollback`.
- Ou revenir à un tag précédent : `git checkout vX.Y.Z-précédent && deploy/update.sh` (reconstruit l'image).
- Il n'y a **pas de snapshot du disque** chez l'hébergeur : la stratégie est « corriger et avancer », avec les
  sauvegardes de `backups/` **et** leur copie hors serveur. Depuis la réinstallation du serveur, l'ancien site ne peut
  plus être relancé (voir [MISE_EN_PRODUCTION.md](MISE_EN_PRODUCTION.md#7-retour-arrière--corriger-et-avancer)).

## Sauvegardes : `deploy/backup.sh`

`deploy/backup.sh [--dir RÉPERTOIRE] [--keep N]` écrit `backups/lexpage-<horodatage>.dump` (droits 600) et affiche son
chemin. `pg_dump` s'exécute **dans le conteneur du service `db`** (`docker compose exec -T db pg_dump ...`), par le socket
local : sa version est toujours celle du serveur, et aucun mot de passe ne circule (ni dans une ligne de commande, ni
dans les journaux). Le service `db` doit tourner : `deploy/update.sh` le démarre. `compose.prod.yaml` exige
`LEXPAGE_IMAGE` pour tout le fichier : `backup.sh`, lancé seul (timer), y met une valeur factice
(`lexpage:backup-unused`), le service `db` n'utilisant pas l'image de l'application. Cette sauvegarde est lancée à
chaque mise à jour ; la sauvegarde **quotidienne** est assurée par `deploy/systemd/lexpage-backup.timer` (03:30, 14
sauvegardes conservées, voir « Tâches planifiées » ci-dessous).

Une sauvegarde qui reste sur le serveur ne protège pas d'une perte du serveur : toujours en garder une copie ailleurs
(surcharge `ExecStartPost=` de `lexpage-backup.service`, voir l'en-tête du fichier), et **vérifier** cette copie
(`sha256sum -c`, `pg_restore --list`, restauration test dans un conteneur `postgres:19` jetable : voir la section 2 du
runbook). Le dump ne contient **pas les avatars** (`static_pub/images/avatars`) : les copier hors serveur de la même façon.

## Tâches planifiées : `deploy/systemd`

Les unités systemd sont versionnées dans `deploy/systemd/` :

| Fichier | Rôle |
| --- | --- |
| `lexpage-task@.service` | Modèle : lance `deploy/task.sh %i`, c'est-à-dire `manage.py %i` dans l'image courante (`.current-image`), dans un conteneur jetable du service `web`. |
| `lexpage-clean.timer` | `clean` (inscriptions non activées et expirées), chaque jour à 04:15. |
| `lexpage-send_by_mail.timer` | `send_by_mail` (notifications par e-mail), toutes les heures ; le code n'envoie qu'à midi. |
| `lexpage-publish_next_post.timer` | `publish_next_post` (billets planifiés), toutes les heures ; reprendre la fréquence de l'ancien crontab si elle était plus fine. |
| `lexpage-backup.service`, `lexpage-backup.timer` | `deploy/backup.sh --keep 14`, chaque jour à 03:30. |

Tous les timers ont `Persistent=true` : une exécution manquée pendant un arrêt du serveur est rattrapée au démarrage.
Les journaux sont dans `journalctl`.

**Installation** (en root, après le premier déploiement, puisque `task.sh` exige `.current-image`) :

```sh
install -m 644 /srv/lexpage/repo/deploy/systemd/lexpage-* /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now lexpage-backup.timer lexpage-clean.timer lexpage-send_by_mail.timer lexpage-publish_next_post.timer
systemctl list-timers 'lexpage-*'
```

Les fichiers supposent l'utilisateur `deploy` et le clone dans `/srv/lexpage/repo`. Pour d'autres valeurs, ne pas modifier
les copies, mais créer une surcharge (`systemctl edit lexpage-task@.service`, puis de même pour `lexpage-backup.service`) :

```ini
[Service]
User=autre-utilisateur
WorkingDirectory=/opt/lexpage/deploy
ExecStart=
ExecStart=/opt/lexpage/deploy/task.sh %i
```

(la ligne `ExecStart=` vide efface la commande d'origine). Les fichiers étant copiés, les **réinstaller** (`install` puis
`daemon-reload`) quand une mise à jour du dépôt les modifie ; les surcharges sont conservées.

**Test à la main** : `systemctl start lexpage-task@clean.service && journalctl -u lexpage-task@clean.service -n 20`, ou
directement `deploy/task.sh clean` en tant que `deploy`. Pour suspendre une tâche : `systemctl disable --now
lexpage-<tâche>.timer`.

## Variables d'environnement (`lexpage.env`)

Lues par `app/settings_production.py` et `app/settings_common.py`. **Modèle commenté : `deploy/lexpage.env.example`** (valeurs
factices, aucun secret ; un test vérifie que chaque variable lue par les réglages y figure) :

| Variable | Obligatoire | Description |
| --- | --- | --- |
| `DJANGO_SECRET_KEY` | oui | Clé secrète Django (longue et aléatoire), **nouvelle** pour la nouvelle installation : `python3 -c 'import secrets; print(secrets.token_urlsafe(64))'`. La changer invalide toutes les sessions (tout le monde doit se reconnecter). |
| `DJANGO_ALLOWED_HOSTS` | oui | Noms d'hôte séparés par des virgules (le premier sert aussi de `SITE_DOMAIN` et au smoke test). |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | oui | Origines avec schéma, par exemple `https://www.example.org`. |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, `POSTGRES_PORT` | oui en pratique | Connexion PostgreSQL (`POSTGRES_HOST=db`, `POSTGRES_PORT=5432`). Les trois premières servent aussi au service `db`, qui crée la base et le rôle au premier démarrage de son volume (voir « PostgreSQL : le service `db` »). |
| `REDIS_LOCATION` | non | `hôte:port` de Redis (`redis:6379` avec ce compose). |
| `DJANGO_CONN_MAX_AGE` | non | Durée de vie des connexions en secondes (défaut 60). `CONN_HEALTH_CHECKS` est actif. |
| `SITE_DOMAIN` | non | Domaine public, si différent du premier hôte autorisé. |
| `ANALYTICS` | non | Code de suivi, **désactivé** (`false`, valeur du modèle et défaut) : l'analytics sera abandonnée après la migration. Le code du gabarit est conservé, mais le service d'analytics n'est pas migré (runbook, 1.4). |
| `DJANGO_ADMINS` | non | `Nom <adresse>` séparés par des virgules (destinataires des erreurs 500). |
| `DJANGO_SERVER_EMAIL`, `DJANGO_DEFAULT_FROM_EMAIL` | non | Adresses d'expédition. |
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS`, `EMAIL_USE_SSL` | non | SMTP (actif seulement si `EMAIL_HOST` est défini). `EMAIL_USE_TLS=true` : STARTTLS (en général port 587) ; `EMAIL_USE_SSL=true` : TLS implicite (en général port **465**). Les deux sont **exclusifs** : les activer ensemble est une erreur de configuration. |
| `RECAPTCHA_PUBLIC_KEY`, `RECAPTCHA_PRIVATE_KEY` | **oui** | Clés reCAPTCHA v2 « case à cocher » créées pour le domaine de production (procédure : [MISE_EN_PRODUCTION.md](MISE_EN_PRODUCTION.md), section 1.3). **Les deux sont obligatoires** : `settings_production` refuse de démarrer si l'une manque (plus aucun repli sur l'ancienne clé publique de `settings_common.py`, qui aurait pu rester sans correspondance avec la clé secrète). |
| `DJANGO_SECURE_PROXY_SSL_HEADER` | non | **Vrai par défaut** : Django se fie à `X-Forwarded-Proto` pour savoir que la requête est en HTTPS (sans cela, il générerait des liens `http://`, par exemple celui des e-mails et des avatars). Valable parce que le déploiement documenté est **toujours** derrière nginx, qui écrase cet en-tête (`proxy_set_header X-Forwarded-Proto $scheme;`) et que gunicorn n'écoute que sur `127.0.0.1`. Mettre `false` pour le désactiver (aucun proxy HTTPS devant) ; ne jamais l'activer si des clients peuvent joindre gunicorn directement. |
| `DJANGO_SECURE_HSTS_SECONDS` | non | Défaut 0. À augmenter progressivement (300, 86400, puis 31536000). |
| `DJANGO_LOG_LEVEL` | non | Niveau de journalisation (défaut `INFO` pour `django`, `WARNING` ailleurs). |
| `GUNICORN_WORKERS`, `GUNICORN_TIMEOUT`, `PORT` | non | Réglages gunicorn de l'image : nombre de workers (défaut 3), délai d'un worker en secondes (défaut 30 ; à augmenter seulement si des requêtes légitimes sont plus longues, en même temps que `proxy_read_timeout` de nginx) et port interne (8000). Le journal d'accès est écrit sur la sortie standard (`docker compose logs web`) : adresse du client (`X-Forwarded-For`), requête, statut, taille et durée. |

`settings_production` active `SecurityMiddleware`, les cookies `Secure` et `X-Content-Type-Options: nosniff`. La
redirection HTTP vers HTTPS est laissée au reverse proxy.

## Réglages du serveur (`deploy/.env`, facultatif)

Lus par `update.sh`, `backup.sh`, `check.sh`, `prune-static.sh` et `docker compose` (les chemins relatifs sont relatifs à
`deploy/` ; préférer des chemins absolus). Modèle : `deploy/env.example` (`cp deploy/env.example deploy/.env`) :

| Variable | Défaut | Rôle |
| --- | --- | --- |
| `LEXPAGE_ENV_FILE` | `./lexpage.env` | Fichier d'environnement de l'application. |
| `LEXPAGE_PORT` | `8000` | Port local (127.0.0.1) de `web`, vers lequel le proxy transmet. |
| `LEXPAGE_STATIC_DIR` | `./static_pub` | Statiques collectés (servis par le proxy) et avatars (`images/avatars`). |
| `LEXPAGE_MEDIA_DIR` | `./media_pub` | Répertoire `media_pub` monté dans l'image (non utilisé aujourd'hui). |
| `LEXPAGE_BACKUP_DIR` | `./backups` | Sauvegardes `pg_dump`. |
| `LEXPAGE_PG_IMAGE` | `postgres:19` | Image du service `db`. Ne changer que le tag correctif : une autre version majeure démarre sur une base vide (voir « Changer de version majeure de PostgreSQL »). |
| `LEXPAGE_STATE_DIR` | `.` | Fichiers `.current-image` et `.previous-image`. |

## Reverse proxy

L'image ne sert **pas** les fichiers statiques (pas de WhiteNoise) : le reverse proxy doit les servir depuis
`LEXPAGE_STATIC_DIR` (rempli par `static-sync`, avatars compris), et les médias depuis `LEXPAGE_MEDIA_DIR`. Les noms de
fichiers statiques contiennent un hash de contenu (`ManifestStaticFilesStorage`) : ils peuvent être mis en cache
indéfiniment (sauf les avatars, dont le nom ne change pas). Exemple nginx :

```nginx
# HTTP : redirection permanente vers HTTPS (sans elle, une adresse http:// ne mène nulle part). Le chemin de
# validation de certbot reste accessible en HTTP (utile avec « certbot --webroot » ; « certbot --nginx » gère
# lui-même ce bloc et peut s'en passer).
server {
    listen 80;
    server_name www.example.org;
    location /.well-known/acme-challenge/ {
        root /var/www/certbot;
    }
    location / {
        return 301 https://$host$request_uri;
    }
}

server {
    listen 443 ssl;
    server_name www.example.org;
    # ssl_certificate ... ;

    location /static/ {
        alias /srv/lexpage/repo/deploy/static_pub/;
        add_header Cache-Control "public, max-age=31536000, immutable";
    }
    location /static/images/avatars/ {
        alias /srv/lexpage/repo/deploy/static_pub/images/avatars/;
        # Les avatars envoyés s'appellent <nom>.upload, extension inconnue de nginx qui enverrait alors
        # application/octet-stream (image non affichée ou téléchargée). Tout est donc servi comme une image : le type
        # réel (jpg, gif ou png) est reconnu par le navigateur d'après le contenu de l'image. `types { }` efface la
        # table des extensions pour qu'aucun nom de fichier ne puisse faire servir autre chose qu'une image.
        types { }
        default_type image/png;
        add_header Cache-Control "public, max-age=3600";
        # À répéter ici : un add_header d'un bloc location remplace ceux des niveaux supérieurs. Empêche un navigateur
        # de « deviner » autre chose qu'une image pour un fichier envoyé par un utilisateur.
        add_header X-Content-Type-Options "nosniff" always;
    }
    location /media/ {
        alias /srv/lexpage/repo/deploy/media_pub/;
        add_header Cache-Control "public, max-age=3600";
    }
    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        # Écrase toute valeur envoyée par le client : indispensable, car DJANGO_SECURE_PROXY_SSL_HEADER (vrai par
        # défaut) fait confiance à cet en-tête pour reconnaître le HTTPS.
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    }
}
```

`static-sync` copie les statiques de façon additive : les anciens fichiers hachés restent donc disponibles pour les
pages encore en cache et pour un retour arrière.

### Nettoyer les anciens statiques : `deploy/prune-static.sh`

Comme la copie est additive, `static_pub/` grossit à chaque version. **De temps en temps** (par exemple tous les
quelques mois, ou si le disque se remplit), supprimer les fichiers hachés devenus inutiles :

```sh
deploy/prune-static.sh --dry-run     # nombre, taille et exemples, sans rien supprimer
deploy/prune-static.sh               # même résumé, confirmation, puis suppression (--yes pour la sauter)
```

Sont conservés : tout fichier cité par le manifeste (`staticfiles.json`) de l'image **courante** ou de l'image
**précédente** (celle de `update.sh --rollback`), les fichiers aux noms non hachés, et **tout `images/avatars/`**, qui n'est
jamais examiné. Le tri est fait dans l'image courante (les fichiers appartiennent à l'UID 10001). Si l'image précédente
est enregistrée mais a disparu, le script s'arrête sans rien supprimer. Le script ne s'exécute jamais tout seul.

## Répétition

`scripts/rehearse_migration.sh` (et le workflow `rehearse-migration.yml`) rejoue tout ceci, `deploy/update.sh` compris,
sur un ancien schéma PostgreSQL 9.6 restauré dans le service `db` (PostgreSQL 19) puis migré. Voir [MISE_EN_PRODUCTION.md](MISE_EN_PRODUCTION.md).

Le serveur actuel (ancien site) utilise un `settings_prod.py` local non versionné : il disparaît avec la réinstallation
(le mainteneur en reporte les réglages dans `lexpage.env`, voir la section 1.3 du runbook). La répétition ne couvre ni
SELinux ni `firewalld` : la répétition complète sur VM temporaire (section 1.5 du runbook) s'en charge.
