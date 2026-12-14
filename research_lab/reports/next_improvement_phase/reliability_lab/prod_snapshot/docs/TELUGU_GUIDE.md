# XAUUSD AI RESEARCH - తెలుగు వాడుక గైడ్

ఇది research మాత్రమే చేసే system. Trades వేయదు (LIVE_TRADING=false). Claude subscription లేకపోయినా పని చేస్తుంది.

## Project folder లో terminal తెరిచి:
- `python main.py status` — PC, data, database స్థితి
- `python main.py data import-lab` — lab project నుండి gold history import (ఒకసారి చేస్తే చాలు)
- `python main.py data report` — data quality report → `reports/data_quality.md`
- `python main.py db backup` — database backup → `database/backups/`
- `python -m pytest -q tests` — అన్ని tests

## ముఖ్యమైనవి
- అన్ని సమయాలు UTC లో ఉంటాయి (IST = UTC + 5:30).
- పాత results ఎప్పుడూ delete / overwrite కావు.
- పని ఎక్కడ ఆగిందో `PROGRESS.md` లో ఉంటుంది.
