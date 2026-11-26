# Smart Life Planner

Read these sources before work:
* /Users/maroofsultan/Documents/Obsidian Vault/CLAUDE.md
* /Users/maroofsultan/Documents/Obsidian Vault/Vault Rules.md
* /Users/maroofsultan/Documents/Obsidian Vault/Smart Life Planner/Smart Life Planner Start Here.md
* /Users/maroofsultan/Documents/Obsidian Vault/Engineering Skills/Skills Start Here.md

Follow their applicable module contracts and skills strictly. Shared rules remain in those owners.
One Django monolith with templates, DRF and PostgreSQL. No separate frontend runtime.
Use Lumen before code discovery and Context7 for current library documentation.
All tools and package installations run in Docker.
One slice at a time. Do not implement later money/trip features in foundation.
Do not initialize, stage, commit, push or deploy unless Maroof explicitly asks.

Commands from this directory:
* Build: docker compose build
* Database: docker compose up -d db
* Migrate local DB: docker compose run --rm web python web/manage.py migrate
* Check: docker compose run --rm web python tools/check.py
* Run: docker compose up -d web
* Assets: built by Docker; npm run check runs inside the Node build stage

Record actual results in the owning vault module/roadmap. Report skipped checks honestly.
