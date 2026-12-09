# VU: laisvos vietos (GitHub Pages)

Statinių failų rinkinys, skirtas **GitHub Pages** ir **GitHub Actions**.

## Kaip paleisti GitHub Pages

1. Sukurkite naują repozitoriją GitHub ir įkelkite visus šio aplanko failus (įskaitant `.github/workflows/update.yml`).
2. Atidarykite repozitorijos **Settings → Pages**:
   - **Source**: `Deploy from a branch`
   - **Branch**: `main` (arba `master`), aplankas `/ (root)`
3. Atidarykite **Settings → Actions → General → Workflow permissions** ir įsitikinkite, kad pasirinkta **Read and write permissions**.
4. Skirtuke **Actions** galite iš karto paspausti **Atnaujinti VU duomenis → Run workflow** (vėliau duomenys bus atnaujinami automatiškai pagal `cron` kas ~5 min.).
