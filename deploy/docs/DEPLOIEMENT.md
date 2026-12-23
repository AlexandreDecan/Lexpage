# Déploiement de Lexpage : référence d'exploitation

> Ce document est la **référence** pour installer et exploiter le serveur. Les décisions établies sont résumées dans
> [README.md](README.md).

Le déploiement est **manuel** : il n'y a ni déploiement automatique depuis GitHub, ni registre d'images, ni secret
GitHub. **`master` est la version déployée** (*rolling release*, sans tag) : le développement se fait dans d'autres
branches. Pour déployer, le mainteneur se connecte au serveur, met à jour un clone du dépôt (`git pull --ff-only`) et
lance **un seul script**, `deploy/update.sh`. Ce script sauvegarde la base, construit l'image `prod` du `Dockerfile`
en local (les assets frontend, `collectstatic` et `DJANGO_SETTINGS_MODULE=settings_production` sont intégrés à l'image
: le serveur n'a besoin ni de Node ni de Python), applique les migrations, démarre les conteneurs et vérifie que le
site répond. PostgreSQL tourne lui aussi dans un conteneur, avec **la même image qu'en développement et en CI**
(`postgres:19`) ; rien n'est installé sur l'hôte pour lui.

> L'utilisateur (`alexandre`), l'emplacement du clone (`/srv/lexpage/repo`) et celui de l'état du serveur
> (`/srv/lexpage/`, voir « Vue d'ensemble ») sont les **valeurs réelles** du serveur, reprises telles quelles par les
> unités de `deploy/systemd/`. Les noms d'hôte (`www.example.org`...) et les autres
> valeurs sont des **placeholders** : les vraies valeurs vont dans les fichiers du serveur (`lexpage.env`, `.env`),
> jamais dans le dépôt.

## Vue d'ensemble

```
serveur
├── nginx (HTTPS, statiques)  ──►  127.0.0.1:8000  ──►  conteneur « web » (gunicorn)  ──►  conteneur « db » (PostgreSQL 19)
│                                                         └──►  conteneur « redis »
├── volume Docker externe lexpage_pgdata  (données de PostgreSQL ; jamais supprimé par docker compose)
├── timers systemd (deploy/systemd)  : sauvegarde quotidienne, clean, send_by_mail, publish_next_post
└── /srv/lexpage  (voir ci-dessous)
```

**Le code et l'état sont séparés.** Le clone (`/srv/lexpage/repo`) ne contient que du code : on peut le supprimer et le
recloner sans rien perdre. Tout ce qui doit survivre (secrets, statiques et avatars, sauvegardes, image déployée) est à
côté, dans `/srv/lexpage/`, désigné par les variables de `server.env` (voir « Réglages du serveur ») :

```
/srv/lexpage/                    propriétaire alexandre ; tout l'état du serveur, HORS du clone
├── repo/                        clone Git, jetable (peut être supprimé et recloné)
│   └── deploy/.env  ──►  /srv/lexpage/server.env   (lien symbolique, ignoré par Git)
├── server.env                   réglages du serveur (chemins ci-dessous), sans secret
├── lexpage.env                  secrets et réglages de l'application (droits 600)
├── static_pub/                  statiques collectés + avatars (images/avatars), UID 10001
├── media_pub/                   UID 10001
├── backups/                     sauvegardes pg_dump (droits 700)
└── .current-image, .previous-image   image déployée et précédente (écrits par update.sh)
```

Services de `deploy/compose.prod.yaml` : `static-sync` (copie additive des statiques de l'image vers l'hôte, puis
s'arrête), `web` (gunicorn, port local 8000), `db` (`postgres:19`, données dans le volume `lexpage_pgdata`, **aucun port publié**
sur l'hôte) et `redis:8`.

## Prérequis serveur

- **Docker CE** (dépôt officiel Docker, pas Podman) avec le plugin `docker compose` (BuildKit est inclus), `curl` et
  `git`. Serveur cible : **AlmaLinux 10**. Podman peut y être installé : ne pas installer
  `podman-docker` (il fournit une fausse commande `docker`) ; les commandes sont dans « Installation du serveur ».
- L'utilisateur **`alexandre`** (le seul compte ajouté sur le serveur, pas d'utilisateur de déploiement dédié),
  membre du groupe `docker` et propriétaire de `/srv/lexpage`.
- Un accès réseau sortant vers Docker Hub (images de base, `redis`, `postgres`) et vers les dépôts de paquets de
  l'image (npm, PyPI) lors du build.
- SELinux (*enforcing* sur AlmaLinux) et `firewalld` : voir plus bas (« SELinux et firewalld »).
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
- **Données** : volume Docker `lexpage_pgdata` (nom réglable par `LEXPAGE_PG_VOLUME`), monté sur `/var/lib/postgresql`
  (les données sont dans le sous-répertoire `19/docker`). Il est déclaré **externe** dans `compose.prod.yaml` :
  - `deploy/update.sh` le crée au **premier** déploiement (aucune version enregistrée) ; si une version est déjà
    déployée et que le volume a disparu, le script s'arrête au lieu d'en créer un vide ;
  - il survit aux mises à jour, aux redémarrages, à `docker compose down` **et à `docker compose down -v`** : compose
    ne supprime jamais un volume externe ;
  - s'il manque, `docker compose up` échoue (« external volume not found ») au lieu de démarrer une base vide ;
  - **seul** `docker volume rm lexpage_pgdata` le supprime. Ne le faire que pour repartir volontairement d'une base
    vide, sauvegarde vérifiée en main (voir « Restaurer une sauvegarde »).
- **Changer le mot de passe** : modifier `POSTGRES_PASSWORD` dans `lexpage.env` ne suffit pas (il ne sert qu'à la
  création). Changer d'abord le mot de passe du rôle, puis `lexpage.env`, puis relancer `deploy/update.sh` :
  ```sh
  cd /srv/lexpage/repo/deploy && export LEXPAGE_IMAGE="$(cut -d' ' -f1 /srv/lexpage/.current-image)"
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
   cd /srv/lexpage/repo/deploy && export LEXPAGE_IMAGE="$(cut -d' ' -f1 /srv/lexpage/.current-image)"
   LEXPAGE_PG_IMAGE=docker.io/library/postgres:19 ./backup.sh               # affiche le chemin de la sauvegarde
   docker compose -f compose.prod.yaml stop web
   ```
3. Démarrer la nouvelle version (le cluster `20/docker` est créé dans le même volume, avec la base et le rôle de
   `lexpage.env`), puis y restaurer la sauvegarde avec la procédure « Restaurer une sauvegarde > Dans une base neuve »,
   **à partir de son étape 2** (le volume existe déjà, il ne faut pas le supprimer).
4. `deploy/update.sh`, puis les vérifications habituelles. Les anciennes données restent dans le sous-répertoire
   `19/docker` du volume tant qu'on ne les supprime pas
   (`docker compose -f compose.prod.yaml exec db rm -rf /var/lib/postgresql/19`), ce qui permet de revenir en arrière
   en remettant `postgres:19`.

### SELinux et firewalld (AlmaLinux)

La CI ne tourne ni sous SELinux ni sous `firewalld` ; ces points ont été validés sur AlmaLinux 10 :

- **`firewalld`** : ouvrir `ssh`, `http`, `https` (`firewall-cmd --permanent --add-service=...`), rien d'autre :
  PostgreSQL et Redis ne publient aucun port, et gunicorn n'écoute que sur `127.0.0.1`. Docker et firewalld
  interagissent (règles écrites par Docker, zone `docker`) : après un changement de pare-feu, vérifier que les
  conteneurs sortent toujours sur le réseau, au besoin `systemctl restart docker`.
- **Montages `:z`** : les trois montages de répertoires de l'hôte de `compose.prod.yaml` portent l'option `:z`
  (étiquette SELinux partagée `container_file_t`, pour que les conteneurs puissent y écrire) ; elle est sans effet sans
  SELinux. Le volume nommé `pgdata` est étiqueté par Docker lui-même. **Le démon Docker doit avoir le support SELinux
  actif**, ce que Docker CE ne fait pas par défaut : `"selinux-enabled": true` dans `/etc/docker/daemon.json` (contrôle :
  `docker info --format '{{.SecurityOptions}}'` contient `name=selinux`). Sans lui, `:z` est ignoré sans message, et
  nginx renvoie 403 sur les statiques sans qu'aucun refus AVC ne soit journalisé.
- **Reverse proxy** : nginx (`httpd_t`) doit pouvoir se connecter à gunicorn (`setsebool -P httpd_can_network_connect 1`)
  et **lire** les statiques et les avatars étiquetés `container_file_t` : module local versionné
  `deploy/selinux/lexpage-nginx.cil` (`semodule -i deploy/selinux/lexpage-nginx.cil`, lecture seule). Sans lui, nginx
  renvoie 403 sur `/static/`, avec un refus AVC dans `/var/log/audit/audit.log`.
- **En cas de blocage**, ne pas passer toute la machine en *permissive* : `semanage permissive -a httpd_t` limite le mode
  permissif à nginx, le temps de relever les refus (`ausearch -m avc -ts recent`) ; `semanage permissive -d httpd_t`
  l'annule.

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

## Installation du serveur

Pour installer un serveur neuf, ou réinstaller celui-ci. Les commandes sont celles d'**AlmaLinux 10**, à exécuter en
`root` ou avec `sudo` sauf mention contraire.

1. **Système.** Mettre à jour, puis **redémarrer avant d'installer Docker** si le noyau a changé : sinon le démon Docker
   refuse de démarrer (« Extension addrtype revision 0 not supported »). Laisser SELinux en *enforcing* (`getenforce`).
   ```sh
   dnf upgrade --refresh
   dnf needs-restarting -r      # indique s'il faut redémarrer
   dnf install -y git curl tar rsync
   ```
2. **Pare-feu** : SSH, HTTP et HTTPS seulement (voir « SELinux et firewalld »).
   ```sh
   systemctl enable --now firewalld
   firewall-cmd --permanent --add-service=ssh --add-service=http --add-service=https
   firewall-cmd --reload && firewall-cmd --list-all
   ```
3. **Docker CE**, depuis le dépôt officiel ([référence](https://docs.docker.com/engine/install/almalinux/)), avec le
   support SELinux du démon, qui n'est **pas** actif par défaut. Le paquet `podman-docker` fournit une fausse commande
   `docker` : le retirer.
   ```sh
   dnf remove -y podman-docker          # en cas de conflit : dnf remove -y podman buildah
   dnf install -y dnf-plugins-core
   dnf config-manager --add-repo https://download.docker.com/linux/alma/docker-ce.repo
   dnf install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
   install -d /etc/docker && printf '{\n  "selinux-enabled": true\n}\n' > /etc/docker/daemon.json
   systemctl enable --now docker
   docker info --format '{{.SecurityOptions}}'     # doit contenir name=selinux
   docker run --rm hello-world && docker compose version
   ```
4. **Utilisateur `alexandre`**, membre de `docker` (accès équivalent à `root`, assumé) et de `wheel` (`sudo`). Se
   reconnecter ensuite pour que les groupes soient pris en compte.
   ```sh
   useradd -m alexandre && passwd alexandre
   usermod -aG docker,wheel alexandre
   install -d -m 700 -o alexandre -g alexandre /home/alexandre/.ssh   # puis y copier la clé publique dans authorized_keys
   ```
5. **Répertoires, réglages et clone**, en tant qu'`alexandre`. `static_pub` et `media_pub` appartiennent à l'UID 10001
   (utilisateur `appuser` de l'image). `lexpage.env` vient du gestionnaire de secrets, ou du modèle
   `deploy/lexpage.env.example` (voir « Variables d'environnement »).
   ```sh
   sudo install -d -o alexandre -g alexandre /srv/lexpage
   cd /srv/lexpage
   sudo install -d -o 10001 -g 10001 static_pub static_pub/images static_pub/images/avatars media_pub
   install -d -m 700 backups
   install -m 600 /chemin/vers/lexpage.env lexpage.env
   # créer aussi server.env : contenu dans « Réglages du serveur »
   git clone https://github.com/AlexandreDecan/lexpage.git repo
   ln -s /srv/lexpage/server.env repo/deploy/.env
   ```
6. **SELinux et nginx** : autoriser nginx à joindre gunicorn et à lire les statiques (voir « SELinux et firewalld »).
   ```sh
   setsebool -P httpd_can_network_connect 1
   semodule -i /srv/lexpage/repo/deploy/selinux/lexpage-nginx.cil && semodule -l | grep lexpage-nginx
   ```
7. **nginx et TLS**, avec la configuration de la section « Reverse proxy ». certbot est dans EPEL.
   ```sh
   dnf install -y nginx && systemctl enable --now nginx
   dnf install -y epel-release && dnf config-manager --set-enabled crb
   dnf install -y certbot python3-certbot-nginx
   certbot --nginx -d www.example.org
   systemctl enable --now certbot-renew.timer      # vérifier : systemctl list-timers '*certbot*'
   certbot renew --dry-run
   ```
8. **Données** : restaurer la dernière sauvegarde (copie hors serveur) et les avatars, en tant qu'`alexandre`. Pour un
   site vide, sauter cette étape.
   ```sh
   cd /srv/lexpage/repo
   deploy/restore.sh --avatars /chemin/vers/avatars.tgz /chemin/vers/lexpage-<horodatage>.dump
   ```
9. **Premier déploiement**, en tant qu'`alexandre` :
   ```sh
   deploy/update.sh --dry-run
   deploy/update.sh
   deploy/check.sh
   ```
   Il n'y a **pas d'image précédente** : en cas d'échec, pas de retour automatique ; corriger la cause et relancer
   `deploy/update.sh`.
10. **Tâches planifiées** : voir « Tâches planifiées ». Vérifier l'envoi d'e-mails avant d'activer
    `lexpage-send_by_mail.timer`.
11. **Contrôles** : connexion et déconnexion, inscription avec reCAPTCHA, e-mail de réinitialisation de mot de passe,
    envoi et affichage d'un avatar, `ausearch -m avc -ts today` sans refus inattendu, puis `deploy/check.sh` après un
    redémarrage du serveur.

### Clone et fichiers de l'hôte

`lexpage.env`, `static_pub/`, `media_pub/`, `backups/` et les fichiers d'état (`.current-image`, `.previous-image`)
sont dans `/srv/lexpage/`, **hors du clone**. Dans le clone, seul le lien `deploy/.env` (vers `/srv/lexpage/server.env`)
est local ; il est ignoré par Git et ne bloque pas `git checkout`.

**Repartir d'un clone neuf** (clone abîmé, modifié par erreur...) ne fait rien perdre :

```sh
cd /srv/lexpage
rm -rf repo
git clone https://github.com/AlexandreDecan/lexpage.git repo
cd repo                                           # master, la version à déployer
ln -s /srv/lexpage/server.env deploy/.env         # À NE PAS OUBLIER
deploy/update.sh --dry-run
```

Sans le lien `deploy/.env`, les scripts prendraient leurs chemins par défaut (dans le clone) ; `update.sh` s'arrête
alors faute de `lexpage.env`, sans rien modifier.

**Avatars et autres fichiers de l'hôte** : ce ne sont pas des volumes Docker mais des répertoires de l'hôte montés
dans les conteneurs ; `docker compose down -v` ne les touche jamais, ni `git clean -x` ou la suppression du clone
puisqu'ils sont hors de celui-ci. Seule une commande sur `/srv/lexpage/` elle-même peut les effacer.
`deploy/prune-static.sh` n'examine jamais `images/avatars/`.

Les avatars ne sont pas dans le dump PostgreSQL : leur copie hors serveur est à prévoir avec celle des sauvegardes
(voir « Sauvegardes »).

## Mettre à jour

```sh
cd /srv/lexpage/repo
git switch master
git pull --ff-only           # la version à déployer est le dernier commit de master
deploy/update.sh             # confirmation demandée ; --yes pour s'en passer
```

Vérifier d'abord que la CI de `master` est verte sur GitHub : `update.sh` ne le contrôle pas.

`deploy/update.sh` enchaîne :

1. **Vérifications** : Docker et `docker compose` disponibles, `lexpage.env` présent avec les droits `600`, arbre Git
   propre, répertoire des avatars présent. Il affiche la version à déployer (le commit), la version actuellement
   déployée, les commits et les migrations nouvelles, puis demande confirmation.
2. **PostgreSQL et Redis** : volume `lexpage_pgdata` créé s'il manque **et** qu'aucune version n'est encore déployée,
   puis services démarrés s'ils ne tournent pas, et attendus jusqu'à leur healthcheck. **Garde-fous** : si une version
   est déjà déployée mais que le volume manque ou que la base est vide (version majeure changée), le script s'arrête
   sans rien modifier.
3. **Sauvegarde** `pg_dump -Fc` horodatée dans `backups/` (`deploy/backup.sh`), contrôlée par `pg_restore --list`.
4. **Construction** de l'image locale `lexpage:<commit>` (`docker compose build`, cible `prod`), et mise à jour des
   images `postgres:19` et `redis:8` (versions correctives).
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
- Si l'ancien code est incompatible avec la base déjà migrée, restaurer d'abord la sauvegarde horodatée de `backups/`
  prise par `update.sh` juste avant la mise à jour (« Restaurer une sauvegarde > Par-dessus la base existante »), puis
  `deploy/update.sh --rollback`.
- Ou revenir à un commit précédent : `git checkout <commit> && deploy/update.sh` (reconstruit l'image). Le clone n'est
  alors plus sur `master` : `git switch master` avant la mise à jour suivante. Pour un retour durable, annuler plutôt le
  changement dans `master` (`git revert`, par une PR), sinon la prochaine mise à jour le redéploie.
- Il n'y a **pas de snapshot du disque** chez l'hébergeur : la stratégie est « corriger et avancer », avec les
  sauvegardes de `backups/` **et** leur copie hors serveur.

## Sauvegardes : `deploy/backup.sh`

`deploy/backup.sh [--dir RÉPERTOIRE] [--keep N]` écrit `/srv/lexpage/backups/lexpage-<horodatage>.dump` (droits 600) et affiche son
chemin. `pg_dump` s'exécute **dans le conteneur du service `db`** (`docker compose exec -T db pg_dump ...`), par le socket
local : sa version est toujours celle du serveur, et aucun mot de passe ne circule (ni dans une ligne de commande, ni
dans les journaux). Le service `db` doit tourner : `deploy/update.sh` le démarre. `compose.prod.yaml` exige
`LEXPAGE_IMAGE` pour tout le fichier : `backup.sh`, lancé seul (timer), y met une valeur factice
(`lexpage:backup-unused`), le service `db` n'utilisant pas l'image de l'application. Cette sauvegarde est lancée à
chaque mise à jour ; la sauvegarde **quotidienne** est assurée par `deploy/systemd/lexpage-backup.timer` (03:30, 14
sauvegardes conservées, voir « Tâches planifiées » ci-dessous).

Une sauvegarde qui reste sur le serveur ne protège pas d'une perte du serveur : toujours en garder une copie ailleurs
(surcharge `ExecStartPost=` de `lexpage-backup.service`, voir l'en-tête du fichier). Le dump ne contient **pas les
avatars** (`static_pub/images/avatars`) : les copier hors serveur de la même façon. Rétention suggérée hors serveur : 8
sauvegardes hebdomadaires et 12 mensuelles.

**Tester une restauration** chaque trimestre, sur une autre machine avec Docker, dans un conteneur PostgreSQL jetable :

```sh
docker run -d --rm --name pgtest -e POSTGRES_PASSWORD=test -v "$PWD":/backup:ro,z postgres:19
until docker exec pgtest pg_isready -h 127.0.0.1 -U postgres; do sleep 1; done
docker exec pgtest createdb -U postgres -E UTF8 -T template0 lexpage
docker exec pgtest pg_restore -U postgres -d lexpage --no-owner --no-acl --exit-on-error /backup/lexpage-<horodatage>.dump
docker exec pgtest psql -U postgres -d lexpage -c 'SELECT count(*) FROM auth_user;'     # comparer avec le site
docker stop pgtest
```

## Restaurer une sauvegarde

Les sauvegardes sont des archives `pg_dump -Fc` (`backups/lexpage-<horodatage>.dump`). `pg_restore` s'exécute **dans le
conteneur `db`** : c'est toujours celui de la version du serveur. Les commandes se lancent depuis `deploy/`, avec
`LEXPAGE_IMAGE` exporté (compose l'exige pour tout le fichier, même pour le service `db` qui ne s'en sert pas) :

```sh
cd /srv/lexpage/repo/deploy
export LEXPAGE_IMAGE="$(cut -d' ' -f1 /srv/lexpage/.current-image 2>/dev/null || echo lexpage:aucune)"
```

### Par-dessus la base existante

Pour revenir à l'état d'une sauvegarde récente (retour arrière après une mise à jour). Les objets existants sont
supprimés puis recréés :

```sh
docker compose -f compose.prod.yaml stop web
docker compose -f compose.prod.yaml exec -T db sh -c \
  'exec pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner --no-acl' < /srv/lexpage/backups/lexpage-<horodatage>.dump
```

puis `deploy/update.sh --rollback` (ou `deploy/update.sh` sur le commit voulu).

### Dans une base neuve

Pour un serveur réinstallé, un volume perdu ou abîmé, une base partiellement migrée, ou un changement de version
majeure. La base et le rôle sont ceux que l'image crée à partir de `lexpage.env` ; le dump est restauré avec ce
rôle, propriétaire de tous les objets (`--no-owner`).

**`deploy/restore.sh`** enchaîne les étapes 1 à 3 ci-dessous (et les avatars), puis affiche des comptages pour l'étape 4 ;
il refuse de supprimer un volume existant sans `--replace` (et ne modifie alors rien). Voir `deploy/restore.sh --help` :

```sh
deploy/restore.sh [--replace] [--avatars avatars.tgz [--strip N]] /chemin/vers/lexpage.dump
deploy/update.sh && deploy/check.sh                                         # étape 5
```

Le détail, pour un changement de version majeure (volume conservé) ou un diagnostic :

1. **Volume neuf** (sauter cette étape pour un changement de version majeure : le volume existe déjà). S'il existe un
   volume à remplacer, le supprimer d'abord, **après avoir vérifié qu'une sauvegarde lisible existe ailleurs** :
   ```sh
   docker compose -f compose.prod.yaml down        # arrête tout ; ne supprime pas le volume (externe)
   docker volume rm lexpage_pgdata                  # seulement s'il existe et doit être remplacé
   docker volume create lexpage_pgdata
   ```
2. **Démarrer `db`** : au premier démarrage sur un volume vide, l'image crée la base et le rôle (UTF8, mot de passe en
   SCRAM).
   ```sh
   docker compose -f compose.prod.yaml up -d --wait db
   ```
3. **Restaurer.** Le schéma `public` et le langage `plpgsql` existent déjà dans la base neuve, et certains dumps
   les recréent : on les retire de la liste, ce qui permet d'arrêter à la première vraie erreur.
   ```sh
   docker compose -f compose.prod.yaml cp /chemin/vers/lexpage.dump db:/tmp/lexpage.dump
   docker compose -f compose.prod.yaml exec -T db sh -c '
     pg_restore --list /tmp/lexpage.dump | grep -v -E " SCHEMA - public |EXTENSION - plpgsql|COMMENT - EXTENSION plpgsql" > /tmp/restore.list &&
     pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner --no-acl --exit-on-error -L /tmp/restore.list /tmp/lexpage.dump'
   docker compose -f compose.prod.yaml exec -T db rm -f /tmp/lexpage.dump /tmp/restore.list
   ```
   `pg_restore` est celui de PostgreSQL 19 : les index sont reconstruits avec les règles de tri de l'image.
4. **Contrôler** : comparer quelques comptages (utilisateurs, billets, messages du board) avec la source, dans la
   console SQL (`docker compose -f compose.prod.yaml exec db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'`).
5. **Redéployer** : `deploy/update.sh` (migrations éventuelles, démarrage, smoke test), puis `deploy/check.sh`.

Les avatars ne sont pas dans le dump : les restaurer dans `/srv/lexpage/static_pub/images/avatars/` (propriétaire UID
10001), avec `deploy/restore.sh --avatars` ou à la main.

## Tâches planifiées : `deploy/systemd`

Les unités systemd sont versionnées dans `deploy/systemd/` :

| Fichier | Rôle |
| --- | --- |
| `lexpage@.service` | Modèle (unité à instances : `lexpage@clean.service`...) : lance `deploy/task.sh %i`, c'est-à-dire `manage.py %i` dans l'image courante (`.current-image`), dans un conteneur jetable du service `web`. |
| `lexpage-clean.timer` | `clean` (inscriptions non activées et expirées), chaque jour à 04:15. |
| `lexpage-send_by_mail.timer` | `send_by_mail` (notifications par e-mail), toutes les heures ; le code n'envoie qu'à midi. |
| `lexpage-publish_next_post.timer` | `publish_next_post` (billets planifiés), toutes les heures. |
| `lexpage-backup.service`, `lexpage-backup.timer` | `deploy/backup.sh --keep 14`, chaque jour à 03:30. |

Tous les timers ont `Persistent=true` : une exécution manquée pendant un arrêt du serveur est rattrapée au démarrage.
Les journaux sont dans `journalctl`.

**Installation** (en root, après le premier déploiement, puisque `task.sh` exige `.current-image`) :

```sh
install -m 644 /srv/lexpage/repo/deploy/systemd/lexpage* /etc/systemd/system/   # lexpage@.service et lexpage-*
systemctl daemon-reload
systemctl enable --now lexpage-backup.timer lexpage-clean.timer lexpage-send_by_mail.timer lexpage-publish_next_post.timer
systemctl list-timers 'lexpage-*'
```

Les fichiers contiennent les valeurs du serveur : utilisateur `alexandre`, clone dans `/srv/lexpage/repo`. Pour d'autres valeurs, ne pas modifier
les copies, mais créer une surcharge (`systemctl edit lexpage@.service`, puis de même pour `lexpage-backup.service`) :

```ini
[Service]
User=autre-utilisateur
WorkingDirectory=/opt/lexpage/deploy
ExecStart=
ExecStart=/usr/bin/bash /opt/lexpage/deploy/task.sh %i
```

(la ligne `ExecStart=` vide efface la commande d'origine). Les fichiers étant copiés, les **réinstaller** (`install` puis
`daemon-reload`) quand une mise à jour du dépôt les modifie ; les surcharges sont conservées.

**Test à la main** : `systemctl start lexpage@clean.service && journalctl -u lexpage@clean.service -n 20`, ou
directement `deploy/task.sh clean` en tant qu'`alexandre`. Pour suspendre une tâche : `systemctl disable --now
lexpage-<tâche>.timer`.

## Variables d'environnement (`lexpage.env`)

Lues par `app/settings_production.py` et `app/settings_common.py`. **Modèle commenté : `deploy/lexpage.env.example`** (valeurs
factices, aucun secret ; un test vérifie que chaque variable lue par les réglages y figure) :

| Variable | Obligatoire | Description |
| --- | --- | --- |
| `DJANGO_SECRET_KEY` | oui | Clé secrète Django (longue et aléatoire), propre à ce serveur : `python3 -c 'import secrets; print(secrets.token_urlsafe(64))'`. La changer invalide toutes les sessions (tout le monde doit se reconnecter). |
| `DJANGO_ALLOWED_HOSTS` | oui | Noms d'hôte séparés par des virgules (le premier sert aussi de `SITE_DOMAIN` et au smoke test). |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | oui | Origines avec schéma, par exemple `https://www.example.org`. |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, `POSTGRES_PORT` | oui en pratique | Connexion PostgreSQL (`POSTGRES_HOST=db`, `POSTGRES_PORT=5432`). Les trois premières servent aussi au service `db`, qui crée la base et le rôle au premier démarrage de son volume (voir « PostgreSQL : le service `db` »). |
| `REDIS_LOCATION` | non | `hôte:port` de Redis (`redis:6379` avec ce compose). |
| `DJANGO_CONN_MAX_AGE` | non | Durée de vie des connexions en secondes (défaut 60). `CONN_HEALTH_CHECKS` est actif. |
| `SITE_DOMAIN` | non | Domaine public, si différent du premier hôte autorisé. |
| `ANALYTICS` | non | Code de suivi, **désactivé** (`false`, valeur du modèle et défaut). Le code du gabarit est conservé. |
| `DJANGO_ADMINS` | non | `Nom <adresse>` séparés par des virgules (destinataires des erreurs 500). |
| `DJANGO_SERVER_EMAIL`, `DJANGO_DEFAULT_FROM_EMAIL` | non | Adresses d'expédition. |
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS`, `EMAIL_USE_SSL` | non | SMTP (actif seulement si `EMAIL_HOST` est défini). `EMAIL_USE_TLS=true` : STARTTLS (en général port 587) ; `EMAIL_USE_SSL=true` : TLS implicite (en général port **465**). Les deux sont **exclusifs** : les activer ensemble est une erreur de configuration. |
| `RECAPTCHA_PUBLIC_KEY`, `RECAPTCHA_PRIVATE_KEY` | **oui** | Clés reCAPTCHA v2 « case à cocher » créées pour le domaine de production (procédure : « Clés reCAPTCHA » ci-dessous). **Les deux sont obligatoires** : `settings_production` refuse de démarrer si l'une manque (plus aucun repli sur l'ancienne clé publique de `settings_common.py`, qui aurait pu rester sans correspondance avec la clé secrète). |
| `DJANGO_SECURE_PROXY_SSL_HEADER` | non | **Vrai par défaut** : Django se fie à `X-Forwarded-Proto` pour savoir que la requête est en HTTPS (sans cela, il générerait des liens `http://`, par exemple celui des e-mails et des avatars). Valable parce que le déploiement documenté est **toujours** derrière nginx, qui écrase cet en-tête (`proxy_set_header X-Forwarded-Proto $scheme;`) et que gunicorn n'écoute que sur `127.0.0.1`. Mettre `false` pour le désactiver (aucun proxy HTTPS devant) ; ne jamais l'activer si des clients peuvent joindre gunicorn directement. |
| `DJANGO_SECURE_HSTS_SECONDS` | non | Défaut 0. À augmenter progressivement (300, 86400, puis 31536000), en relançant `deploy/update.sh` à chaque palier : HSTS est difficile à annuler, ne passer au suivant qu'une fois HTTPS validé partout, sous-domaines compris. |
| `DJANGO_LOG_LEVEL` | non | Niveau de journalisation (défaut `INFO` pour `django`, `WARNING` ailleurs). |
| `GUNICORN_WORKERS`, `GUNICORN_TIMEOUT`, `PORT` | non | Réglages gunicorn de l'image : nombre de workers (défaut 3), délai d'un worker en secondes (défaut 30 ; à augmenter seulement si des requêtes légitimes sont plus longues, en même temps que `proxy_read_timeout` de nginx) et port interne (8000). Le journal d'accès est écrit sur la sortie standard (`docker compose logs web`) : adresse du client (`X-Forwarded-For`), requête, statut, taille et durée. |

`settings_production` active `SecurityMiddleware`, les cookies `Secure` et `X-Content-Type-Options: nosniff`. La
redirection HTTP vers HTTPS est laissée au reverse proxy.

### Clés reCAPTCHA

Le formulaire d'inscription utilise le widget `ReCaptchaV2Checkbox`. Pour créer ou remplacer les clés
([documentation de Google](https://docs.cloud.google.com/recaptcha/docs/create-key-website)) :

1. Créer une clé de type **reCAPTCHA v2, « Je ne suis pas un robot » (case à cocher)**, ni v3 ni « invisible », pour le
   domaine de production (et le domaine nu, s'il est servi).
2. Reporter la clé de site dans `RECAPTCHA_PUBLIC_KEY` et la clé secrète dans `RECAPTCHA_PRIVATE_KEY`.
   `django-recaptcha` utilise l'API classique `siteverify` : il faut une clé secrète compatible avec cette API.
3. Relancer `deploy/update.sh`, puis tester une inscription : avec une clé du mauvais type ou du mauvais domaine, toutes
   les inscriptions échouent, sans autre symptôme qu'un message de captcha invalide.

## Réglages du serveur (`deploy/.env`)

Lus par `update.sh`, `backup.sh`, `restore.sh`, `check.sh`, `prune-static.sh`, `task.sh` et `docker compose`, depuis `deploy/.env`.

**En production**, `deploy/.env` est un **lien symbolique** vers `/srv/lexpage/server.env`, qui place tout l'état hors du
clone (voir « Vue d'ensemble ») :

```sh
# /srv/lexpage/server.env
LEXPAGE_ENV_FILE=/srv/lexpage/lexpage.env
LEXPAGE_STATIC_DIR=/srv/lexpage/static_pub
LEXPAGE_MEDIA_DIR=/srv/lexpage/media_pub
LEXPAGE_BACKUP_DIR=/srv/lexpage/backups
LEXPAGE_STATE_DIR=/srv/lexpage
```

Ailleurs, le fichier est facultatif : sans lui, les défauts ci-dessous s'appliquent (les chemins
relatifs sont relatifs à `deploy/`). Modèle commenté : `deploy/env.example` :

| Variable | Défaut | Rôle |
| --- | --- | --- |
| `LEXPAGE_ENV_FILE` | `./lexpage.env` | Fichier d'environnement de l'application. |
| `LEXPAGE_PORT` | `8000` | Port local (127.0.0.1) de `web`, vers lequel le proxy transmet. |
| `LEXPAGE_STATIC_DIR` | `./static_pub` | Statiques collectés (servis par le proxy) et avatars (`images/avatars`). |
| `LEXPAGE_MEDIA_DIR` | `./media_pub` | Répertoire `media_pub` monté dans l'image (non utilisé aujourd'hui). |
| `LEXPAGE_BACKUP_DIR` | `./backups` | Sauvegardes `pg_dump`. |
| `LEXPAGE_PG_IMAGE` | `postgres:19` | Image du service `db`. Ne changer que le tag correctif : une autre version majeure démarre sur une base vide (voir « Changer de version majeure de PostgreSQL »). |
| `LEXPAGE_PG_VOLUME` | `lexpage_pgdata` | Volume Docker externe des données PostgreSQL, créé par `update.sh` au premier déploiement. Ne pas changer ensuite. |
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
        alias /srv/lexpage/static_pub/;
        add_header Cache-Control "public, max-age=31536000, immutable";
    }
    location /static/images/avatars/ {
        alias /srv/lexpage/static_pub/images/avatars/;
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
        alias /srv/lexpage/media_pub/;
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
