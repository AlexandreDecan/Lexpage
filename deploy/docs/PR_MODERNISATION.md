# Texte prêt à coller pour la PR finale `update/modernisation` vers `master`

> Ce fichier contient le titre et la description de la PR finale (ne pas l'ouvrir avant que le mainteneur l'ait décidé).
> Les liens `#NNN` sont ceux du dépôt `AlexandreDecan/lexpage`.

**Titre** : Modernisation de Lexpage : Python 3.14, Django 5.2, PostgreSQL 19, frontend moderne, Docker et CI GitHub Actions (v4.4.0)

---

## Résumé

Cette PR amène `master` de Python 3.6 / Django 2.0 (serveur obsolète, dépendances de 2018 à 2020) à une pile actuelle,
testée en CI, déployable à la main depuis un clone du dépôt avec un seul script. Elle regroupe six étapes.

| Étape | PR | Contenu |
| --- | --- | --- |
| Préalable | #201 | Migration de la CI de Travis vers GitHub Actions (sur `master`). |
| 1 | #202 | Django 5.2 et Python 3.13 (paliers 2.2, 3.2, 4.2, 5.2), migrations vérifiées. |
| 2 | #203 | Dépendances Python verrouillées et modernisées (`pyproject.toml`, `uv.lock`). |
| 3 | #204 | Chaîne frontend : Dart Sass, npm, bibliothèques JS à jour (plus de Ruby, Compass ni Grunt). |
| 4 | #205 | Environnement de développement Docker, Ruff, pre-commit, documentation. |
| Externe | #206, #207 (commit `f7c8186`) | Dockerfile modernisé et mise à jour des dépendances, contribution de Julien Dessaux (adyxax). |
| 5 | #208 | CI/CD GitHub Actions, `settings_production` piloté par l'environnement, image Docker de production, Dependabot, CodeQL, audit hebdomadaire. |
| 6 | #209 | Préparation de la mise en production : répétition de migration, runbook, PostgreSQL 19, déploiement manuel `deploy/update.sh`, retrait du workflow de déploiement. |

L'étape 6 apporte notamment :

- `scripts/rehearse_migration.sh` et `.github/workflows/rehearse-migration.yml` : répétition complète de la migration
  (ancien schéma PostgreSQL 9.6 avec données volumineuses, `pg_dump` 9.6, `pg_restore` dans PostgreSQL 19,
  `deploy/update.sh`, smoke tests HTTP, rapport en artefact) ; commande `generate_fake_data` ;
- `docs/MISE_EN_PRODUCTION.md` (runbook de la réinstallation du serveur) et `docs/DEPLOIEMENT.md` (procédure courante) ;
- **déploiement manuel** : `deploy/update.sh` (vérifications, sauvegarde, build local, migrations, démarrage, smoke test,
  `--rollback`) et `deploy/backup.sh` ; **suppression de `deploy.yml`** (plus de job SSH, de publication GHCR,
  d'*environment* `production` ni de secrets `DEPLOY_*`) ;
- **PostgreSQL 19 en conteneur partout** : service `db` de `deploy/compose.prod.yaml` en production (volume `pgdata`,
  aucun port publié, sauvegarde par `pg_dump` dans le conteneur), même image dans `compose.yaml` pour le développement
  (`scripts/dev.sh` ; plus de SQLite) et en CI ; avatars persistants (`static_pub/images/avatars`), montages de l'hôte
  avec `:z` (SELinux) ;
- `deploy/check.sh` (diagnostic de PostgreSQL et de l'application), `deploy/prune-static.sh` (nettoyage des anciens statiques hachés),
  modèles `deploy/lexpage.env.example` et `deploy/env.example`, commande `manage.py https_avatars` ;
- `settings_production` : erreurs 500 envoyées aux `ADMINS`, clés reCAPTCHA **obligatoires**, `EMAIL_USE_SSL`,
  `DJANGO_SECURE_PROXY_SSL_HEADER` vrai par défaut (derrière nginx) ; gunicorn : journal d'accès et `GUNICORN_TIMEOUT` ;
- runbook adapté à une **réinstallation sous CentOS Stream ou Fedora Server** (Docker CE,
  `firewalld`, SELinux, certbot, timers systemd) et à l'absence de snapshot : sauvegardes hors serveur vérifiées et
  répétition complète sur VM temporaire ;
- correction de `manage.py clean` (`BaseCommand`) et de `Profile.avatar` (champ statique ; règle « https seulement en
  production » dans le formulaire, migration `profile.0003` sans effet SQL) ;
- CI sur PostgreSQL 19 (entrée de référence et Selenium) ; retrait de Pillow (vulnérabilités connues, plus utilisé).

## Versions avant et après

| Composant | Avant (`master`) | Après |
| --- | --- | --- |
| Python | 3.6 | **3.14** |
| Django | 2.0.13 | **5.2.x** (LTS) |
| PostgreSQL (production) | 9.6 | **19** (conteneur `postgres:19`, le même en développement et en CI) |
| Serveur d'application | gunicorn 19.9 | gunicorn 23 (dans une image Docker `python:3.14-slim-trixie`) |
| Pilote PostgreSQL | psycopg2 2.7 | psycopg 3.3 |
| Cache | `django-redis-cache` 1.8, Redis (client 2.x) | backend Redis natif de Django, client redis 5.3, Redis 7 (Docker) |
| Django REST framework | 3.11 | 3.18 |
| django-recaptcha | 1.5 | 4.1 |
| django-widget-tweaks | 1.4.5 | 1.6 |
| Markdown | 2.6.11 | 3.11 |
| Minification | jsmin, csscompressor | rjsmin, rcssmin |
| Tests | selenium 3.9, coverage 4.5, coveralls | selenium 4.55, coverage 7.18, Ruff 0.14 (lint et format) |
| Gestion des dépendances | `requirements_*.txt` | `pyproject.toml` + `uv.lock` (uv) |
| Node.js | 16 (CI uniquement, pour Grunt) | **26** |
| Build CSS | Ruby 2.7 + Compass 1.0 + Sass 3.4 + Grunt | Dart Sass 1.109 + Autoprefixer + scripts npm |
| Nunjucks | 3.0.1 | 3.2.4 |
| jQuery | 2.1.4 | 4.1 |
| Bootstrap | 3.3.5 | 5.3 (apparence d'origine conservée) |
| Dates (JS) | Moment.js 2.11, moment-datepicker | Day.js 1.11, champ de date natif du navigateur |
| Font Awesome | 4.x ancien | 7.3 (Free) |
| lodash, Modernizr, autohidingnavbar | versions vendored anciennes | retirés (JavaScript natif) |
| Système (image) | Debian bullseye (CI) | Debian trixie |
| CI | Travis puis GitHub Actions (Python 3.6) | GitHub Actions : lint, frontend, tests (3.14 / 5.2, expérimentaux 3.15, Django 6, PostgreSQL 19), Selenium, image Docker, CodeQL, audit, répétition de migration |
| Déploiement | script manuel sur un serveur obsolète | image Docker construite sur le serveur par `deploy/update.sh`, sans déploiement automatique |

## Changements visibles pour les utilisateurs

- **Déconnexion par formulaire POST** (un lien direct vers la déconnexion ne fonctionne plus, c'est voulu par Django).
- **Sessions** : nouvelle `DJANGO_SECRET_KEY` pour la nouvelle installation, donc tout le monde doit se reconnecter une fois.
- **Liens de réinitialisation de mot de passe** émis avant la migration : invalides.
- **Mots de passe** : hachages mis à jour automatiquement à la connexion suivante (rien à faire).
- **CSS et JS** rechargés par les navigateurs (noms de fichiers hachés) ; jQuery 4, Bootstrap 5, Font Awesome 7 et Day.js (à la place de Moment) ; sélecteur de date natif du navigateur ;
  bouton de partage Google+ (service fermé en 2019) retiré.
- Thèmes, minichat, board, blog, messagerie : mêmes fonctionnalités, sur la nouvelle pile.
- Les avatars déjà envoyés sont conservés si `static_pub/images/avatars` est restauré (voir le runbook).
- **Avatars en production : adresse en `https://` uniquement.** Les avatars du site enregistrés en `http://` sont réécrits
  en `https://` par `manage.py https_avatars` (une fois, après le premier déploiement) ; les avatars hébergés ailleurs en
  `http://` restent stockés, et l'utilisateur qui réédite son profil devra passer l'adresse en `https://` (ou envoyer un
  fichier).

## Actions manuelles obligatoires

1. **Sauvegardes et répétition** (pas de snapshot possible : stratégie « corriger et avancer ») : sauvegardes complètes
   **hors serveur** et vérifiées (sommes de contrôle, `pg_restore --list`, restauration test dans un conteneur
   `postgres:19`), inventaire et sauvegarde des **autres services** hébergés ; **répétition complète de l'installation sur
   une VM temporaire** (même distribution) avec le dump réel, avant de toucher au serveur. Runbook, sections 1.4, 1.5 et 2.
2. **Vérifier sur l'ancien serveur** `SHOW standard_conforming_strings;` (doit valoir `on`, sinon refaire le dump avec les
   outils 19) et l'encodage UTF8 (runbook 1.2).
3. **Répéter la migration sur un dump réel** : `scripts/rehearse_migration.sh --dump prod.dump` (runbook 1.1).
4. **Préparer `lexpage.env`** (`cp deploy/lexpage.env.example deploy/lexpage.env && chmod 600 ...`) : relire l'ancien
   `settings_prod.py` (table et méthode du runbook 1.3), générer une **nouvelle `DJANGO_SECRET_KEY`**, créer de
   **nouvelles clés reCAPTCHA v2 « case à cocher »** pour le domaine de production (**les deux clés sont obligatoires**),
   reprendre le SMTP (`EMAIL_USE_TLS` ou `EMAIL_USE_SSL`), définir `DJANGO_CSRF_TRUSTED_ORIGINS` et `DJANGO_ADMINS`
   (destinataires des erreurs 500), `ANALYTICS=false`.
5. **Installer la pile sur le serveur** (CentOS Stream ou Fedora Server probable, runbook section 3) : Docker CE (pas
   Podman), `firewalld` (SSH, HTTP, HTTPS), **SELinux** (lecture des statiques par nginx : à valider sur le serveur
   réel), nginx et certbot. Rien à installer pour PostgreSQL : c'est le service `db`.
6. **Restaurer** : `pg_restore` du dump dans le service `db`, avatars dans `static_pub/images/avatars/`, puis premier
   déploiement (`deploy/update.sh` puis `deploy/check.sh`), `manage.py https_avatars` (une fois), et recréer les trois **tâches planifiées** `send_by_mail`, `publish_next_post` et `clean`
   (timers systemd, runbook 4.4).
7. **Passer cette PR (étape 6) en « prêt pour relecture »** (le mainteneur ; impossible depuis l'API REST utilisée ici).
8. **Après la fusion** : créer le tag **`v4.4.0`**, restreindre la création des tags `v*`, lancer `audit.yml` et
   `rehearse-migration.yml` à la main (possible seulement une fois sur `master`), mettre à jour les protections de branche.
   **Supprimer l'*environment* `production` et les secrets `DEPLOY_*` s'ils existent** (probablement jamais créés).
9. Mettre en place la **sauvegarde quotidienne hors serveur** (timer systemd, voir `docs/DEPLOIEMENT.md`) et augmenter
   `DJANGO_SECURE_HSTS_SECONDS` progressivement.

Aucun secret ni *environment* GitHub n'est nécessaire (le déploiement n'est plus automatisé).

## Ordre recommandé

1. Fusionner la PR de l'étape 6 dans `update/modernisation`, puis relire une dernière fois la CI et le rapport de
   répétition (artefact `rapport-repetition-pg19`).
2. Répétition sur dump réel (runbook, section 1.1) et sur VM temporaire (1.5) ; préparation et sauvegardes vérifiées hors serveur (sections 1 et 2).
3. **Fusionner cette PR** (`update/modernisation` vers `master`) ; vérifier que `ci.yml` est vert sur `master`.
4. **Créer le tag `v4.4.0`** sur le commit de fusion (aucun workflow ne s'y déclenche).
5. Pendant la fenêtre de maintenance, sur le serveur : `git clone`, `git checkout v4.4.0`, restauration, puis
   `deploy/update.sh` (sections 3 et 4 du runbook).
6. Vérifications post-déploiement, surveillance pendant 48 h, nettoyage (sections 5 à 8).

Runbook complet : [`docs/MISE_EN_PRODUCTION.md`](MISE_EN_PRODUCTION.md). Procédure courante :
[`docs/DEPLOIEMENT.md`](DEPLOIEMENT.md).

## Points de vigilance

- **Pas de retour arrière** vers l'ancienne application une fois le serveur réinstallé et **pas de snapshot** : tout
  repose sur les sauvegardes hors serveur vérifiées et sur la répétition sur VM temporaire ; ensuite on corrige et on
  avance (runbook, section 7).
- PostgreSQL 19 est très récent : la CI (entrée de référence et Selenium) et la répétition sont les validations à ce jour.
  Notes de version [lues](https://www.postgresql.org/docs/19/release-19.html) : `md5` déprécié (SCRAM déjà utilisé),
  **`standard_conforming_strings` toujours `on`** (à vérifier sur l'ancien serveur avant le dump), `MULE_INTERNAL` supprimé
  (UTF8 exigé), recherche plein texte sans objet (aucun `tsvector`), RADIUS et JIT sans impact.
- `deploy/update.sh --rollback` ne défait pas les migrations ; au premier déploiement il n'y a pas d'image précédente.
- Les avatars sont écrits dans `static_pub/images/avatars` (et non dans `media_pub`) : ce répertoire doit être restauré
  et appartenir à l'UID 10001 ; sous SELinux, les montages portent `:z`.
- **SELinux et `firewalld` ne sont testés ni par la CI ni par la répétition** (runner Ubuntu) : nginx doit lire des
  fichiers `container_file_t` (module `audit2allow` ou statiques servis par un conteneur). À valider sur la VM de
  répétition puis sur le serveur réel.
- `makemigrations --check` est propre avec `settings_dev`, `settings_build` **et** `settings_production` (le validateur
  d'URL dépendant de `SITE_SCHEME` a été retiré du modèle ; la règle « https seulement en production » est dans
  `ChangeProfileForm.clean_avatar`).
