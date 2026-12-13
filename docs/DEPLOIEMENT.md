# Déploiement de Lexpage (image Docker construite sur le serveur)

Le déploiement est **manuel** : il n'y a ni déploiement automatique depuis GitHub, ni registre d'images, ni secret
GitHub. À chaque version, le mainteneur se connecte au serveur, met à jour un clone du dépôt (`git checkout vX.Y.Z`)
et lance **un seul script**, `deploy/update.sh`. Ce script sauvegarde la base, construit l'image `prod` du `Dockerfile`
en local (les assets frontend, `collectstatic` et `DJANGO_SETTINGS_MODULE=settings_production` sont intégrés à
l'image : le serveur n'a besoin ni de Node ni de Python), applique les migrations, démarre les conteneurs et vérifie
que le site répond. Voir aussi le runbook de la première mise en production :
[MISE_EN_PRODUCTION.md](MISE_EN_PRODUCTION.md).

> Tous les noms d'hôte, chemins et valeurs ci-dessous sont des **placeholders**. Les vraies valeurs vont dans les
> fichiers du serveur (`lexpage.env`, `.env`), jamais dans le dépôt.

## Vue d'ensemble

```
serveur
├── nginx (HTTPS, statiques)  ──►  127.0.0.1:8000  ──►  conteneur « web » (gunicorn)  ──►  PostgreSQL (hôte)
│                                                         └──►  conteneur « redis »
└── /srv/lexpage/repo  (clone Git)  +  fichiers locaux ignorés par Git : lexpage.env, .env, static_pub/, media_pub/, backups/
```

Services de `deploy/compose.prod.yaml` : `static-sync` (copie additive des statiques de l'image vers l'hôte, puis
s'arrête), `web` (gunicorn, port local 8000), `redis:7` et `pgtools` (outils `pg_dump`/`pg_restore`/`psql`, profil `tools`,
lancé à la demande par `backup.sh` et `check.sh`, jamais par `up`). **PostgreSQL n'est pas dans Docker** : il tourne sur l'hôte.

## Prérequis serveur

- **Docker CE** (dépôt officiel Docker, pas Podman) avec le plugin `docker compose` (BuildKit est inclus), `curl` et
  `git`. Sur CentOS Stream / Fedora Server (famille RHEL, `dnf`), Podman est souvent installé : ne pas installer
  `podman-docker` (il fournit une fausse commande `docker`) ; les commandes sont dans
  [MISE_EN_PRODUCTION.md](MISE_EN_PRODUCTION.md#3-réinstallation-et-installation-de-la-pile). Debian et Ubuntu restent
  possibles (dépôt apt de Docker, dépôt apt de PGDG).
- Un utilisateur de déploiement membre du groupe `docker`.
- Un accès réseau sortant vers Docker Hub (images de base, `redis`, `postgres`) et vers les dépôts de paquets de
  l'image (npm, PyPI) lors du build.
- Une base PostgreSQL sur l'hôte (**19** visée, depuis le dépôt PGDG ; 17 testée aussi), voir plus bas.
- Sous SELinux (CentOS, Fedora, RHEL) et `firewalld` : voir plus bas (« SELinux et firewalld »).
- Un reverse proxy qui termine HTTPS (voir plus bas).
- Aucun client PostgreSQL requis sur l'hôte : `pg_dump` s'exécute dans un conteneur `postgres` éphémère (service
  `pgtools` de `compose.prod.yaml`).

## PostgreSQL sur l'hôte, joint depuis Docker

Le conteneur `web` joint la base par le nom `host.docker.internal`, que `extra_hosts: host.docker.internal:host-gateway`
(dans `compose.prod.yaml`) fait pointer vers la passerelle du pont Docker (en général `172.17.0.1`). Dans
`lexpage.env` : `POSTGRES_HOST=host.docker.internal`. Pour que cela fonctionne :

1. **`listen_addresses`** doit inclure l'adresse du pont Docker (`postgresql.conf`, sur CentOS/Fedora avec PGDG :
   `/var/lib/pgsql/19/data/postgresql.conf`) :
   ```
   listen_addresses = 'localhost,172.17.0.1'
   ```
   Vérifier l'adresse avec `docker network inspect bridge --format '{{(index .IPAM.Config 0).Gateway}}'`. Cette adresse
   n'existe qu'une fois Docker démarré : faire démarrer PostgreSQL après `docker.service` (`systemctl edit
   postgresql-19` avec `[Unit] After=docker.service` ; le nom de l'unité dépend de la distribution : `postgresql-19`
   avec PGDG sur la famille RHEL, `postgresql@19-main` sur Debian/Ubuntu), ou utiliser `listen_addresses = '*'` **à
   condition** que le pare-feu bloque le port 5432 depuis l'extérieur.
2. **`pg_hba.conf`** : une entrée `scram-sha-256` limitée au **sous-réseau fixe** du réseau compose, avant toute règle
   plus large. Le sous-réseau est **fixé** par `compose.prod.yaml` (`networks.default.ipam`, variable
   `LEXPAGE_DOCKER_SUBNET`, `172.30.249.0/24` par défaut) : pas besoin de deviner la plage choisie par Docker.
   ```
   host  lexpage  lexpage  172.30.249.0/24  scram-sha-256
   ```
   **Toutes** les connexions à PostgreSQL doivent venir de ce sous-réseau : l'application (`web`, `compose run web
   migrate`) **et la sauvegarde**, qui passe par le service `pgtools` du même compose (voir « Sauvegardes »). Un conteneur
   lancé par un simple `docker run` utiliserait le pont par défaut (`172.17.0.0/16`) et serait refusé par cette règle.
   Si `LEXPAGE_DOCKER_SUBNET` est modifié (par exemple parce que `172.30.249.0/24` chevauche un réseau existant), adapter
   cette règle et celle du pare-feu. Recharger avec `systemctl reload postgresql-19` (ou `postgresql`). Les mots de
   passe doivent être stockés en SCRAM (`password_encryption = 'scram-sha-256'`, valeur par défaut des versions
   récentes) : l'authentification `md5` est dépréciée (PostgreSQL 19 l'accepte encore mais émet un avertissement) et ne
   doit plus être utilisée.
3. **Rôle et base** (en UTF8) :
   ```sql
   CREATE ROLE lexpage LOGIN PASSWORD '<mot de passe>';
   CREATE DATABASE lexpage OWNER lexpage ENCODING 'UTF8' TEMPLATE template0;
   ```
4. Le pare-feu de l'hôte ne doit pas exposer le port 5432 publiquement, **mais doit l'ouvrir au sous-réseau Docker**
   (section suivante).

### SELinux et firewalld (CentOS Stream, Fedora Server)

À valider sur le serveur réel (ni la CI ni la répétition ne tournent sous SELinux ni `firewalld`) :

- **`firewalld`** : ouvrir `ssh`, `http`, `https` (`firewall-cmd --permanent --add-service=...`), et autoriser le
  sous-réseau Docker (`172.30.249.0/24`) à joindre le port **5432** de l'hôte : règle riche limitée à ce sous-réseau
  dans la zone de l'interface du pont du réseau compose, ou interface du pont dans la zone `trusted`. Le détail
  est dans [MISE_EN_PRODUCTION.md](MISE_EN_PRODUCTION.md#3-réinstallation-et-installation-de-la-pile) (étape 3.5). Docker
  et firewalld interagissent (règles écrites par Docker, zone `docker`) : après un changement de pare-feu, vérifier que
  les conteneurs sortent toujours sur le réseau, au besoin `systemctl restart docker`.
- **Montages `:z`** : les trois montages de répertoires de l'hôte de `compose.prod.yaml` portent l'option `:z`
  (étiquette SELinux partagée `container_file_t`, pour que les conteneurs puissent y écrire) ; elle est sans effet sans
  SELinux. Le démon Docker doit avoir le support SELinux actif (`docker info --format '{{.SecurityOptions}}'` contient
  `name=selinux`, sinon `"selinux-enabled": true` dans `/etc/docker/daemon.json`).
- **Reverse proxy** : nginx (`httpd_t`) doit pouvoir se connecter à gunicorn (`setsebool -P httpd_can_network_connect 1`)
  et **lire** les statiques et les avatars étiquetés `container_file_t` : module local généré avec `audit2allow` après
  un essai, ou statiques servis par un conteneur nginx/Caddy qui partage les volumes. Voir
  [MISE_EN_PRODUCTION.md](MISE_EN_PRODUCTION.md#3-réinstallation-et-installation-de-la-pile) (étape 3.6).

### Diagnostic : `deploy/check.sh`

Quand une sauvegarde ou une mise à jour échoue, ou après tout changement de pare-feu, de `pg_hba.conf` ou de
`postgresql.conf` (et après un redémarrage de la machine), **`deploy/check.sh`** vérifie en une fois, sans rien modifier,
tout ce dont dépend l'accès à PostgreSQL, avec des messages `[ OK ]`, `[AVERT.]`, `[ÉCHEC]` et une indication de la
cause probable :

1. **la connexion de la sauvegarde** : le service `pgtools` (réseau du compose) exécute `SELECT 1` avec les `POSTGRES_*`
   de `lexpage.env` ; les refus de `pg_hba.conf`, de mot de passe, de nom d'hôte et les délais dépassés (pare-feu) sont
   reconnus ;
2. **le sous-réseau du réseau compose** : doit être `LEXPAGE_DOCKER_SUBNET` (celui de `pg_hba.conf` et du pare-feu) ;
3. **`listen_addresses`** (lu par `SHOW listen_addresses`) : doit inclure l'adresse du pont Docker (`172.17.0.1` en
   général), `*` ou `0.0.0.0` ;
4. **la connexion de l'application** : `manage.py check --database default` puis une connexion Django, dans l'image
   courante (`--image <image>` pour en tester une autre, ou avant le premier déploiement) ;
5. **l'ordre de démarrage** : l'unité systemd `postgresql*` doit déclarer `After=docker.service`, et avoir démarré après
   Docker (sinon, après un redémarrage de la machine, l'adresse du pont n'existe pas encore et PostgreSQL n'y écoute pas).

```sh
deploy/check.sh                  # code de sortie 1 s'il y a au moins un [ÉCHEC]
```

Le contrôle 5 ne fonctionne que si PostgreSQL tourne sur la machine sous systemd ; sinon il demande une vérification à la
main (avertissement). Le script n'envoie rien au réseau en dehors de l'hôte et n'affiche jamais le mot de passe.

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
6. Vérifier sans rien modifier, puis lancer : `deploy/check.sh` (accès à PostgreSQL ; le contrôle 4 est ignoré tant
   qu'aucune image n'est construite), `deploy/update.sh --dry-run`, puis `deploy/update.sh`.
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
2. **Sauvegarde** `pg_dump -Fc` horodatée dans `backups/` (`deploy/backup.sh`), contrôlée par `pg_restore --list`.
3. **Construction** de l'image locale `lexpage:<commit>` (`docker compose build`, cible `prod`).
4. **Migrations** : `migrate -v 2` dans un conteneur éphémère (la durée de chaque migration est affichée).
5. **Démarrage** : copie des statiques (`static-sync`) puis `up -d`.
6. **Smoke test** : `/` répond 200, les archives de blog du mois répondent 200, et le `css/style.css` haché listé dans
   `staticfiles.json` existe dans le répertoire des statiques.
7. Si le démarrage ou le smoke test échoue, l'image précédente (`.previous-image`) est relancée **sans reconstruction**.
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
  export PGHOST=host.docker.internal PGPORT=5432 PGUSER=lexpage PGDATABASE=lexpage
  read -rs -p 'Mot de passe du rôle lexpage : ' PGPASSWORD; export PGPASSWORD
  docker compose -f compose.prod.yaml run --rm -T --no-deps pgtools \
    pg_restore --clean --if-exists --no-owner --no-acl < backups/lexpage-<horodatage>.dump
  ```
  La restauration passe par le service `pgtools` (réseau du compose, seul accepté par `pg_hba.conf`), le dump arrivant
  sur l'entrée standard ; puis `deploy/update.sh --rollback`.
- Ou revenir à un tag précédent : `git checkout vX.Y.Z-précédent && deploy/update.sh` (reconstruit l'image).
- Il n'y a **pas de snapshot du disque** chez l'hébergeur : la stratégie est « corriger et avancer », avec les
  sauvegardes de `backups/` **et** leur copie hors serveur. Depuis la réinstallation du serveur, l'ancien site ne peut
  plus être relancé (voir [MISE_EN_PRODUCTION.md](MISE_EN_PRODUCTION.md#7-retour-arrière--corriger-et-avancer)).

## Sauvegardes : `deploy/backup.sh`

`deploy/backup.sh [--dir RÉPERTOIRE] [--keep N]` écrit `backups/lexpage-<horodatage>.dump` (droits 600) et affiche son
chemin. **Choix pour `pg_dump`** : il s'exécute dans un conteneur `postgres:19` éphémère (`LEXPAGE_PG_IMAGE`, dont la
version majeure doit être >= celle du serveur) qui se connecte comme l'application (`POSTGRES_HOST=host.docker.internal`,
résolu par `extra_hosts`). L'hôte, lui, ne sait pas résoudre ce nom, et un `pg_dump` installé sur l'hôte devrait avoir la
bonne version majeure.

**Par le réseau du compose, pas par `docker run`** : le conteneur est le service **`pgtools`** de `compose.prod.yaml`
(profil `tools`, jamais démarré par `up`), lancé par `docker compose run --rm -T --no-deps pgtools pg_dump ...`. Il rejoint
ainsi le réseau du compose, dont le sous-réseau fixe (`LEXPAGE_DOCKER_SUBNET`) est le **seul** que `pg_hba.conf` et le
pare-feu autorisent ; un `docker run` aurait utilisé le pont par défaut (`172.17.0.0/16`) et aurait été refusé.
`compose run` crée le réseau s'il n'existe pas encore (premier déploiement). Les variables `PG*` sont dérivées des
`POSTGRES_*` de `lexpage.env` et transmises par l'environnement : le mot de passe n'apparaît ni dans les journaux ni dans
une ligne de commande. `compose.prod.yaml` exige `LEXPAGE_IMAGE` pour tout le fichier : `backup.sh`, lancé seul (timer),
y met une valeur factice (`lexpage:backup-unused`), le service `pgtools` n'utilisant pas l'image de l'application. Cette
sauvegarde est lancée à chaque mise à jour ; pour une sauvegarde **quotidienne hors serveur**, un timer systemd :

```ini
# /etc/systemd/system/lexpage-backup.service
[Unit]
Description=Sauvegarde PostgreSQL de Lexpage
After=docker.service postgresql-19.service

[Service]
Type=oneshot
User=deploy
ExecStart=/srv/lexpage/repo/deploy/backup.sh --keep 14
# Copie hors du serveur (à adapter : rsync, rclone, ...) :
# ExecStartPost=/usr/bin/rclone copy /srv/lexpage/repo/deploy/backups remote:lexpage-backups --max-age 2d

# /etc/systemd/system/lexpage-backup.timer
[Unit]
Description=Sauvegarde quotidienne de Lexpage

[Timer]
OnCalendar=*-*-* 03:30:00
Persistent=true

[Install]
WantedBy=timers.target
```

Activer avec `systemctl enable --now lexpage-backup.timer` (sur Debian/Ubuntu, `postgresql.service` à la place de
`postgresql-19.service`). Une sauvegarde qui reste sur le serveur ne protège pas d'une perte du serveur : toujours en
garder une copie ailleurs, et **vérifier** cette copie (`sha256sum -c`, `pg_restore --list`, restauration test dans un
conteneur `postgres:19` jetable : voir la section 2 du runbook).

Les **tâches planifiées** de l'application (`send_by_mail`, `publish_next_post`, `clean`) sont aussi des timers systemd :
voir la section 4 du runbook.

## Variables d'environnement (`lexpage.env`)

Lues par `app/settings_production.py` et `app/settings_env.py`. **Modèle commenté : `deploy/lexpage.env.example`** (valeurs
factices, aucun secret ; un test vérifie que chaque variable lue par les réglages y figure) :

| Variable | Obligatoire | Description |
| --- | --- | --- |
| `DJANGO_SECRET_KEY` | oui | Clé secrète Django (longue et aléatoire), **nouvelle** pour la nouvelle installation : `python3 -c 'import secrets; print(secrets.token_urlsafe(64))'`. La changer invalide toutes les sessions (tout le monde doit se reconnecter). |
| `DJANGO_ALLOWED_HOSTS` | oui | Noms d'hôte séparés par des virgules (le premier sert aussi de `SITE_DOMAIN` et au smoke test). |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | oui | Origines avec schéma, par exemple `https://www.example.org`. |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, `POSTGRES_PORT` | oui en pratique | Connexion PostgreSQL (`POSTGRES_HOST=host.docker.internal`). Lues aussi par `backup.sh`. |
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
| `LEXPAGE_PG_IMAGE` | `postgres:19` | Image fournissant `pg_dump` (version majeure >= celle du serveur). |
| `LEXPAGE_STATE_DIR` | `.` | Fichiers `.current-image` et `.previous-image`. |
| `LEXPAGE_DOCKER_SUBNET` | `172.30.249.0/24` | Sous-réseau **fixe** du réseau compose, à autoriser dans `pg_hba.conf` et le pare-feu. À changer s'il chevauche un réseau existant (puis adapter `pg_hba.conf`). |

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
sur un ancien schéma PostgreSQL 9.6 migré vers PostgreSQL 19 et 17. Voir [MISE_EN_PRODUCTION.md](MISE_EN_PRODUCTION.md).

Le serveur actuel (ancien site) utilise un `settings_prod.py` local non versionné : il disparaît avec la réinstallation
(le mainteneur en reporte les réglages dans `lexpage.env`, voir la section 1.3 du runbook). La répétition ne couvre ni
SELinux ni `firewalld` : la répétition complète sur VM temporaire (section 1.5 du runbook) s'en charge.
