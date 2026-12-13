# Runbook : mise en production de Lexpage v4.4.0 (réinstallation complète du serveur)

Checklist exécutable pour passer de l'ancien site (Python 3.6, Django 2.0, gunicorn 19, `django-redis-cache`,
`settings_prod.py` local, PostgreSQL 9.6 selon le mainteneur) à la nouvelle pile (Python 3.14, Django 5.2, image Docker
construite sur le serveur, PostgreSQL 19 sur l'hôte). Procédure courante de mise à jour : [DEPLOIEMENT.md](DEPLOIEMENT.md).

> Placeholders : `serveur.example.org`, `/srv/lexpage`, `deploy` (utilisateur), `lexpage` (rôle et base). Aucune valeur
> réelle, aucun secret et aucun dump ne doit entrer dans le dépôt.

## Contexte et décisions

- **Le même serveur est entièrement réinstallé** (nouvelle distribution). L'ancien système **disparaît** : il n'y a pas de
  retour arrière vers l'ancienne application par un simple basculement. Les seules vraies portes de sortie sont un
  **snapshot complet du disque** pris avant la réinstallation (si l'hébergeur le permet) et des **sauvegardes complètes
  stockées hors du serveur**.
- **D'autres services tournent sur ce serveur.** Leur migration est hors périmètre de ce runbook, mais ils doivent être
  inventoriés et sauvegardés avant la réinstallation (voir la section « Autres services »).
- **Déploiement manuel** : pas de GitHub Actions de déploiement, pas de secrets GitHub, pas d'*environment*. On clone le
  dépôt sur le serveur, on se place sur le tag et on lance `deploy/update.sh`.
- **Premier tag de production : `v4.4.0`**, créé par le mainteneur **après** la fusion de `update/modernisation` dans
  `master` (aucun workflow ne réagit aux tags).
- **PostgreSQL cible : 19** (sortie le 2026-11-19), installé depuis la distribution sur l'hôte, hors Docker. Django 5.2 n'a
  été validé sur PostgreSQL 19 que par la répétition de ce dépôt (`rehearse-migration.yml`) et l'entrée non bloquante de
  `ci.yml`. À relire dans les [notes de version de PostgreSQL 19](https://www.postgresql.org/docs/19/release-19.html) :
  fin éventuelle de l'authentification par mot de passe `md5` (ce runbook impose **SCRAM-SHA-256**) et suppression
  éventuelle d'un encodage rare (la base doit être en **UTF8**).

### Durées estimées (à confirmer par la répétition sur dump réel)

| Phase | Durée indicative | Interruption du site |
| --- | --- | --- |
| Préparation (J-14 à J-1) | quelques heures réparties | non |
| Sauvegarde finale + vérification + snapshot | 30 à 60 min | oui (ancienne application arrêtée) |
| Réinstallation du système et installation de la pile | 2 à 4 h | oui |
| Restauration, premier déploiement, vérifications | 1 à 2 h (build Docker : 5 à 10 min) | oui |
| **Fenêtre de maintenance totale à annoncer** | **6 à 8 h** (prévoir une marge) | |

## 1. Préparation (J-14 à J-1), sans interruption de service

### 1.1 Répéter sur un dump réel

Sur une machine de confiance avec Docker (pas sur le serveur de production), avec un dump récent
(`pg_dump -Fc`) de la base actuelle :

```sh
git clone https://github.com/AlexandreDecan/lexpage.git && cd lexpage && git checkout update/modernisation
scripts/rehearse_migration.sh --dump /chemin/vers/prod.dump --targets "19"
```

Le dump (`*.dump`, `*.sql`, `*.sql.gz` sont dans `.gitignore`) ne doit jamais être commité. Le script restaure le dump dans
PostgreSQL 19, lance `deploy/update.sh` (sauvegarde, build de l'image `prod`, migrations, démarrage, smoke test),
compare les comptages de lignes avant et après, vérifie l'encodage et SCRAM, et écrit `artifacts/rehearsal/report-pg19.md`
avec la **durée réelle de chaque migration**. Relever ces durées pour dimensionner la fenêtre. Sans mot de passe connu,
fournir `--login-user` et `--login-password` pour tester la connexion (sinon seules les pages publiques le sont).

### 1.2 Relevé de l'existant (à consigner dans un document privé)

- [ ] Version de PostgreSQL : `SELECT version();` (attendu 9.6.x) et `SHOW server_encoding;` (attendu `UTF8`) ;
- [ ] Taille de la base : `SELECT pg_size_pretty(pg_database_size('<base>'));`
- [ ] Taille de `static_pub/images/avatars` (les avatars envoyés par les utilisateurs sont stockés **dans `static_pub`**,
      pas dans `media_pub`) et de `media_pub` : `du -sh` ;
- [ ] Configuration du reverse proxy (vhosts, redirections HTTP vers HTTPS, en-têtes de cache, `alias` des statiques) ;
- [ ] Certificats TLS (Let's Encrypt ? méthode et fichiers de renouvellement) ;
- [ ] Tâches cron (`crontab -l` de chaque utilisateur, `/etc/cron.*`, timers systemd) : le code contient les commandes
      `send_by_mail` (e-mails de notifications en attente, prévue pour un passage horaire, envoi à 12 h),
      `publish_next_post` (publication planifiée des billets) et des rappels d'anniversaire. Les recréer (section 4) ;
- [ ] Ancien `settings_prod.py` (copie hors du serveur, **jamais dans Git**) ;
- [ ] Domaines et noms d'hôte servis, enregistrements DNS (TTL à abaisser à J-2).

### 1.3 Correspondance `settings_prod.py` vers `lexpage.env`

| Ancien réglage (`settings_prod.py`) | Variable de `deploy/lexpage.env` | Remarque |
| --- | --- | --- |
| `SECRET_KEY` | `DJANGO_SECRET_KEY` | **Conserver l'ancienne** est la condition pour garder les sessions valides (non vérifié par la répétition : le format de signature des sessions a changé avec Django 3.1, à contrôler sur le dump réel) ; en générer une nouvelle (`python -c "import secrets; print(secrets.token_urlsafe(64))"`) déconnecte tout le monde. |
| `ALLOWED_HOSTS` | `DJANGO_ALLOWED_HOSTS` | Séparés par des virgules ; le premier sert aussi de `SITE_DOMAIN` et au smoke test. |
| *(nouveau)* | `DJANGO_CSRF_TRUSTED_ORIGINS` | Obligatoire : origines avec schéma, p. ex. `https://www.example.org`. |
| `DATABASES` (`NAME`, `USER`, `PASSWORD`) | `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | `POSTGRES_HOST=host.docker.internal`, `POSTGRES_PORT=5432`. Nouveau mot de passe, stocké en SCRAM. |
| `CACHES` (`django-redis-cache`) | `REDIS_LOCATION=redis:6379` | Redis est fourni par le compose, neuf : rien à migrer. |
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS` | idem | Reprendre la configuration SMTP à l'identique. |
| `ADMINS` / `MANAGERS` | `DJANGO_ADMINS` | Format `Nom <adresse>,...` : destinataires des erreurs 500. |
| `SERVER_EMAIL`, `DEFAULT_FROM_EMAIL` | `DJANGO_SERVER_EMAIL`, `DJANGO_DEFAULT_FROM_EMAIL` | |
| `RECAPTCHA_PUBLIC_KEY`, `RECAPTCHA_PRIVATE_KEY` | idem | Il faut des clés **reCAPTCHA v2 (case à cocher)**. La clé publique actuelle est ancienne : la vérifier sur la console reCAPTCHA (domaines autorisés) avant la bascule, sinon l'inscription échoue. |
| `ANALYTICS`, `SITE_DOMAIN` | idem | Facultatifs. |
| `DEBUG`, `STATIC_ROOT`, `MEDIA_ROOT`, `LOGGING` | *(supprimés)* | Fixés par `settings_production` (logs sur la sortie standard des conteneurs). |
| *(nouveau)* | `DJANGO_SECURE_PROXY_SSL_HEADER=true`, `DJANGO_SECURE_HSTS_SECONDS=0` | `true` si nginx envoie `X-Forwarded-Proto`. HSTS à 0 au départ, voir la section 7. |

La liste complète des variables est dans [DEPLOIEMENT.md](DEPLOIEMENT.md). Préparer `lexpage.env` hors du serveur
(gestionnaire de secrets) et le copier en `chmod 600` après la réinstallation.

### 1.4 Autres services du serveur

Leur migration est **hors périmètre**. Avant la réinstallation, les inventorier et les sauvegarder :

| Service | Données et configuration à sauvegarder | Sauvegarde faite le | Copie hors serveur vérifiée |
| --- | --- | --- | --- |
| *(à compléter : nom, version, rôle)* | | | |
| | | | |

À relever aussi : services systemd actifs (`systemctl list-units --type=service --state=running`), ports ouverts
(`ss -tlnp`), bases de données autres que Lexpage (`psql -l`), répertoires `/etc`, `/var/www`, `/srv`, `/home`, `/opt`,
`/var/lib`, certificats, clés SSH, tâches cron, DNS et e-mail éventuellement hébergés.

### 1.5 Snapshot du disque

- [ ] L'hébergeur permet-il un **snapshot complet** du disque (et de le conserver pendant la fenêtre) ? Tester la
      procédure à l'avance si possible.
- [ ] **Si ce n'est pas possible, c'est un risque majeur** : le seul retour arrière devient « corriger et avancer » à
      partir des sauvegardes (section 7). À valider explicitement par le mainteneur avant de continuer.

### 1.6 Éléments GitHub

Il n'y a **plus** d'*environment* `production`, de secrets `DEPLOY_*` ni de workflow de déploiement. À faire :

- [ ] Fusionner `update/modernisation` dans `master` (texte de PR prêt : [PR_MODERNISATION.md](PR_MODERNISATION.md)) ;
- [ ] Choisir et annoncer le tag : **`v4.4.0`** (à créer seulement après la fusion, sur le commit validé) ;
- [ ] Restreindre la création des tags `v*` aux mainteneurs (*Settings > Rules*) ;
- [ ] Après la fusion, lancer **une fois** `audit.yml` et `rehearse-migration.yml` en manuel (*Run workflow*) : ils ne sont
      lançables à la main qu'une fois présents sur `master`.

### 1.7 Préparer le matériel de bascule

- [ ] Copie hors serveur de `lexpage.env` prêt, de la clé SSH de déploiement et de la configuration nginx ;
- [ ] Texte de la page de maintenance et message d'annonce aux utilisateurs ;
- [ ] Liste de pages à parcourir pour la vérification des 4 thèmes (section 5) ;
- [ ] Accès à la console de l'hébergeur (réinstallation, snapshot, console de secours).

## 2. Sauvegarde finale, en début de fenêtre de maintenance

1. **Page de maintenance** (ou arrêt de l'ancienne application) pour figer les écritures.
2. **Sauvegardes** (adapter les noms ; exécuter sur l'ancien serveur) :
   ```sh
   umask 077; mkdir -p /root/final-backup && cd /root/final-backup
   pg_dump -Fc -U <role> -h localhost -f lexpage.dump <base>
   pg_dumpall --globals-only -U postgres -f globals.sql
   tar czf media_pub.tgz -C <répertoire du site>/app media_pub
   tar czf static_avatars.tgz -C <répertoire du site>/app static_pub/images/avatars
   tar czf config.tgz /etc/nginx /etc/letsencrypt /etc/cron* /var/spool/cron <chemin de settings_prod.py> /etc/systemd/system
   # + les données et la configuration des autres services (section 1.4)
   sha256sum * > SHA256SUMS
   ```
3. **Copie hors du serveur**, puis **vérification** :
   ```sh
   rsync -av /root/final-backup/ <destination hors serveur>:lexpage-final-backup/
   # sur la destination :
   cd lexpage-final-backup && sha256sum -c SHA256SUMS
   pg_restore --list lexpage.dump | head        # l'archive doit être lisible
   ```
   Le mieux est un **test de restauration** réel du dump dans une base jetable (c'est ce que fait la répétition de la
   section 1.1, à relancer sur ce dump final si le temps le permet).
4. **Snapshot du disque** par l'hébergeur, si possible. Noter son identifiant et l'heure.

**Point de non-retour : ne pas réinstaller tant que les sommes de contrôle et la liste du dump ne sont pas vérifiées
hors du serveur.**

## 3. Réinstallation et installation de la pile

Les services des autres applications sont hors périmètre : les réinstaller selon leurs propres procédures.

1. **Nouvelle distribution.** Mises à jour de sécurité, nom d'hôte, heure (NTP), langue UTF-8.
2. **Pare-feu** : autoriser SSH, 80 et 443 ; **ne pas** exposer 5432 ni 8000.
3. **Utilisateur de déploiement** (`deploy`), clé SSH, membre du groupe `docker` :
   ```sh
   adduser --disabled-password deploy && usermod -aG docker deploy
   ```
4. **Docker Engine et plugin Compose** (dépôt officiel Docker, ou paquets de la distribution), puis
   `docker run --rm hello-world`.
5. **PostgreSQL 19 depuis la distribution** (ou le dépôt officiel PGDG si la distribution ne le propose pas encore),
   puis la configuration de [DEPLOIEMENT.md](DEPLOIEMENT.md#postgresql-sur-lhôte-joint-depuis-docker) :
   - `postgresql.conf` : `listen_addresses = 'localhost,172.17.0.1'` (adresse du pont Docker) ; PostgreSQL démarré après
     Docker ; `password_encryption = 'scram-sha-256'` ;
   - `pg_hba.conf` : `host lexpage lexpage 172.16.0.0/12 scram-sha-256`, sans règle `md5` ;
   - rôle et base en UTF8 :
     ```sql
     CREATE ROLE lexpage LOGIN PASSWORD '<mot de passe>';
     CREATE DATABASE lexpage OWNER lexpage ENCODING 'UTF8' TEMPLATE template0;
     ```
   - contrôle : `SHOW server_version;`, `SELECT pg_encoding_to_char(encoding) FROM pg_database WHERE datname='lexpage';`,
     `SELECT left(rolpassword, 14) FROM pg_authid WHERE rolname='lexpage';` (doit afficher `SCRAM-SHA-256$`).
6. **Reverse proxy et TLS** : nginx et Let's Encrypt (`certbot`), avec l'exemple de [DEPLOIEMENT.md](DEPLOIEMENT.md#reverse-proxy)
   (statiques, **avatars**, médias, proxy vers `127.0.0.1:8000`, `X-Forwarded-Proto`). Restaurer ou réémettre les certificats.
7. **Clone et répertoire de déploiement** :
   ```sh
   sudo install -d -o deploy -g deploy /srv/lexpage
   sudo -u deploy git clone https://github.com/AlexandreDecan/lexpage.git /srv/lexpage/repo
   cd /srv/lexpage/repo && sudo -u deploy git checkout v4.4.0
   cd deploy
   sudo install -d -o 10001 -g 10001 static_pub static_pub/images static_pub/images/avatars media_pub
   sudo -u deploy install -d -m 700 backups
   # lexpage.env (copié depuis le gestionnaire de secrets), droits 600 :
   sudo -u deploy install -m 600 /chemin/vers/lexpage.env lexpage.env
   ```
   `static_pub` et `media_pub` appartiennent à l'UID **10001** (utilisateur `appuser` de l'image). `static_pub/images/avatars`
   est monté dans le conteneur : c'est là que sont écrits les avatars envoyés.

## 4. Restauration et premier déploiement

1. **Restaurer le dump** dans PostgreSQL 19 (le rôle propriétaire est `lexpage`, `--no-owner --role` y rattache les objets).
   Le schéma `public` et le `plpgsql` du dump existent déjà dans la base cible (le dump d'un PostgreSQL 9.6 contient
   `CREATE SCHEMA public`) et le commentaire de `plpgsql` échouerait sous `--role` : on les exclut de la restauration.
   ```sh
   cd /root/restore   # contient lexpage.dump
   pg_restore --list lexpage.dump | grep -v -E ' SCHEMA - public |EXTENSION - plpgsql|COMMENT - EXTENSION plpgsql' > restore.list
   sudo -u postgres pg_restore -d lexpage --no-owner --no-acl --role=lexpage --exit-on-error -L restore.list lexpage.dump
   ```
   (`pg_restore` doit être de PostgreSQL 19 : les index sont reconstruits avec les règles de tri de la nouvelle
   distribution, ce qui évite tout souci de collation.) Contrôle : comparer quelques `SELECT count(*)` (utilisateurs,
   billets, messages du board) avec l'ancien serveur. La répétition a vérifié l'absence de perte pour toutes les tables.
2. **Restaurer les fichiers** : avatars dans `static_pub/images/avatars/` (`tar xzf static_avatars.tgz --strip-components=3`
   adapté au chemin de l'archive, puis `chown -R 10001:10001 static_pub/images/avatars`), et `media_pub` si besoin.
3. **Premier déploiement**, depuis le clone :
   ```sh
   cd /srv/lexpage/repo
   deploy/update.sh --dry-run     # vérifications sans rien modifier
   deploy/update.sh               # sauvegarde, build, migrate, démarrage, smoke test
   ```
   Pas besoin de vider Redis : il est neuf. Le script affiche la durée de chaque migration.
   - ⚠️ Lors de ce **premier** déploiement, il n'y a **pas d'image précédente** : le retour automatique est sans effet.
     En cas d'échec, corriger la cause (`docker compose -f deploy/compose.prod.yaml logs web`) et relancer le script, ou
     restaurer le dump.
4. **Tâches planifiées** à recréer (cron ou timers systemd de l'utilisateur `deploy`) :
   ```sh
   # chaque heure, à 12 h : e-mails de notifications (send_by_mail) ; chaque jour : publication planifiée des billets
   0 * * * * cd /srv/lexpage/repo/deploy && docker compose -f compose.prod.yaml run --rm -T --no-deps web python manage.py send_by_mail
   ```
   avec `LEXPAGE_IMAGE=$(cut -d' ' -f1 .current-image)` exporté dans l'environnement du cron. Adapter selon l'ancien
   crontab relevé en 1.2. Ajouter le timer de sauvegarde quotidienne hors serveur ([DEPLOIEMENT.md](DEPLOIEMENT.md)).
   ⚠️ La commande `clean` (suppression des inscriptions expirées) est **cassée** (`NoArgsCommand` n'existe plus depuis
   Django 1.10) : ne pas la planifier avant correction.
5. **Basculer le DNS** (si l'adresse change), puis retirer la page de maintenance.

## 5. Vérifications post-déploiement

À cocher une à une, navigateur privé puis compte connecté :

- [ ] Connexion, **déconnexion (POST)**, inscription **avec reCAPTCHA**, réinitialisation de mot de passe (e-mail reçu) ;
- [ ] Minichat (envoi, `@mention`, notification), notifications, board (lecture, réponse, citation), blog (lecture,
      brouillon, proposition), messagerie privée, recherche ;
- [ ] Flatpages : édito, à propos, aide au balisage (BBCode, Markdown) ;
- [ ] Les **4 thèmes** (Lexpage, Nowel, Saint-Patrick, Halloween), choisis dans le profil, en parcourant : accueil,
      billet, liste des billets, board (discussion longue), profil, messagerie, formulaire d'inscription, page 404 ;
- [ ] **Avatars** : affichage des anciens (profil d'un ancien membre) et envoi d'un nouveau (le fichier apparaît dans
      `static_pub/images/avatars/` et s'affiche) ;
- [ ] Flux RSS (`/posts/rss/`, `/board/rss/`), API REST (`/board/api/message/<id>/`, suggestions d'utilisateurs),
      embeds de liens via `noembed.com` (le navigateur contacte `https://noembed.com`), envoi d'e-mails ;
- [ ] Tâches planifiées (exécution manuelle de `send_by_mail` et `publish_next_post`) ;
- [ ] **Console JS sans erreur** sur les pages principales (outils de développement) ;
- [ ] En-têtes : `X-Content-Type-Options: nosniff`, cookies `Secure`, `curl -sI https://<site>/static/css/style.<hash>.css`
      (cache longue durée) ; les statiques ont un nom haché ;
- [ ] `docker compose -f deploy/compose.prod.yaml ps` (tout `healthy`), journaux sans erreur 500.

## 6. Effets pour les utilisateurs

- Les **sessions** ne restent valides que si l'ancien `SECRET_KEY` est conservé ; sinon, tout le monde doit se reconnecter.
- Les **liens de réinitialisation de mot de passe** émis avant la migration sont invalides.
- Les **hachages de mots de passe** sont mis à jour automatiquement à la connexion suivante (PBKDF2 passe de
  100 000 itérations, valeur par défaut de Django 2.0, à 1 000 000, valeur de Django 5.2 : la répétition le vérifie sur un
  compte de test).
- Les **CSS et JS** sont rechargés par les navigateurs (noms de fichiers hachés).
- Les nouvelles pages d'erreur, de connexion et la déconnexion par formulaire POST (un lien GET vers la déconnexion ne
  fonctionne plus) sont visibles.

## 7. Retour arrière, selon le moment de l'échec

| Moment | Action | Durée |
| --- | --- | --- |
| **Avant la réinstallation** (sections 1 et 2) | Rien à défaire : retirer la page de maintenance et rallumer l'ancienne application. | 5 min |
| **Réinstallation commencée ou terminée, avant la restauration** | Restaurer le **snapshot** du disque. Sans snapshot : réinstaller l'ancienne pile n'est pas réaliste, la stratégie devient « corriger et avancer » à partir des sauvegardes hors serveur. | 30 à 90 min avec snapshot |
| **Premier déploiement en échec** (migrations, démarrage, smoke test) | Pas d'image précédente. Lire les journaux, corriger, relancer `deploy/update.sh`. Si la base est partiellement migrée : supprimer et recréer la base `lexpage`, puis refaire la restauration du dump (section 4.1). | 15 à 60 min |
| **Défaut découvert après la mise en ligne** | Défaut mineur : correctif et nouveau tag (`deploy/update.sh`). Défaut bloquant : restaurer le dump d'avant migration et redéployer le tag corrigé ; `deploy/update.sh --rollback` n'est utile qu'à partir de la seconde version déployée. | 30 à 90 min |

**Critères de décision** (à valider avant la fenêtre) : si, deux heures après le début de la restauration, le site ne
répond pas ou si un défaut touche l'authentification, la perte de données ou l'écriture en base, on arrête de corriger
et on applique la ligne correspondante. Toute décision de restaurer le snapshot est prise par le mainteneur.

## 8. Après la mise en production

- [ ] **Surveillance des erreurs 500 pendant 48 h** (e-mails aux `DJANGO_ADMINS`, `docker compose logs web`) ;
- [ ] **Montée progressive de `DJANGO_SECURE_HSTS_SECONDS`** : 300, puis 86400, puis 31536000, en relançant
      `deploy/update.sh` après chaque modification de `lexpage.env` (HSTS est difficile à annuler : ne passer au palier
      suivant qu'une fois HTTPS validé partout, sous-domaines compris) ;
- [ ] **Sauvegardes** : timer quotidien (`deploy/backup.sh --keep 14`, [DEPLOIEMENT.md](DEPLOIEMENT.md)) avec copie
      **hors serveur** ; rétention suggérée : 14 quotidiennes sur le serveur, 8 hebdomadaires et 12 mensuelles hors
      serveur ; **test de restauration trimestriel** ; conserver les sauvegardes d'avant mise à jour tant que la version
      n'est pas stabilisée ;
- [ ] Supprimer les branches `update/etape-*` et `upgrade/*` (une fois la fusion faite) ;
- [ ] Lancer manuellement `audit.yml` et `rehearse-migration.yml` depuis *Actions > Run workflow* (possible seulement
      une fois ces workflows sur `master`) ;
- [ ] Supprimer l'ancien `settings_prod.py` et les anciennes archives de configuration du serveur (elles contiennent des
      secrets), après avoir vérifié qu'une copie chiffrée existe hors serveur.

## Annexe : ce que la répétition a vérifié (et ce qu'elle ne vérifie pas)

`rehearse-migration.yml` (ou `scripts/rehearse_migration.sh`) : ancien schéma de `master` (Python 3.6, Django 2.0) sur
PostgreSQL 9.6 avec plusieurs milliers d'utilisateurs, billets, sujets et messages de board, conversations, messages de
minichat, notifications et slogans (`generate_fake_data`) ; `pg_dump -Fc` 9.6 ; `pg_restore` dans PostgreSQL 19 et 17 ;
`deploy/update.sh` (sauvegarde par conteneur `postgres` éphémère, build, `migrate` via `host.docker.internal`, démarrage,
smoke test) ; comptages avant et après ; encodage UTF8 ; SCRAM ; `migrate --check`, `makemigrations --check`,
`check --deploy` ; second passage idempotent ; smoke test HTTP complet (pages, RSS, API, statique haché, avatar,
connexion, déconnexion POST). Rapports : artefacts `rapport-repetition-pg19` et `rapport-repetition-pg17` du workflow.

**Non vérifié** : vos vraies données (d'où la répétition sur dump réel, 1.1), le reverse proxy et TLS, les e-mails
sortants, reCAPTCHA, `noembed.com`, les vues qui exigent des données réelles spécifiques, les 4 thèmes visuellement, et
les durées sur le matériel réel.
