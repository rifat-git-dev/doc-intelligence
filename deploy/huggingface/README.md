---
title: DocIntel
emoji: 🧾
colorFrom: indigo
colorTo: yellow
sdk: docker
app_port: 7860
pinned: false
short_description: Invoice extraction, validation and search
---

# DocIntel: document intelligence demo

Upload invoices as PDF, scans, photos, Excel or CSV. Each document is read (OCR where needed), its
invoice data is extracted to structured JSON, every figure is validated, and everything becomes
searchable by keyword and by meaning.

The demo is password protected. Ask the owner for the sign-in details.

**Notes**

- Uploaded documents are stored only for the life of the container. A restart clears them.
- After 48 hours without visits the Space sleeps; the first visit then takes a minute or two.
- Use sample or synthetic documents only. AI extraction runs on the Gemini free tier, where Google may
  use submitted content to improve its products.
