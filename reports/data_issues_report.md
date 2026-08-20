# Task 4 — Data Issues Report

Generated automatically by `db/merge.py` from the issues it detected and handled while ingesting the 3 source files.


## gig_worker (2 issues)

1. **Fully blank row**
2. **Row had columns shifted/rotated by one; realigned automatically** — e.g. `realigned to Isha Chopra / ISHA.CHOPRA95@MAILTEST.EXAMPLE.ORG`

## cbnexus (1 issues)

1. **Repeated header row embedded mid-file, skipped**

## cross-source (6 issues)

1. **Same name 'Arjun Mehta' resolves to 3 DIFFERENT people (no shared email/phone between them) - could be the same person or a coincidence. NOT auto-merged.** — e.g. `naukri:arjun.mehta9@example.in, gig_worker:arjun.mehta77@mailtest.example.org, cbnexus:9000000272`
2. **Same name 'Deepak Nair' resolves to 2 DIFFERENT people (no shared email/phone between them) - could be the same person or a coincidence. NOT auto-merged.** — e.g. `naukri:deepak.nair44@example.com, gig_worker:deepak.nair57@example.in`
3. **Same name 'Manish Bhatia' resolves to 2 DIFFERENT people (no shared email/phone between them) - could be the same person or a coincidence. NOT auto-merged.** — e.g. `gig_worker:manish.bhatia3@example.com, cbnexus:9000000161`
4. **Same name 'Divya Chopra' resolves to 2 DIFFERENT people (no shared email/phone between them) - could be the same person or a coincidence. NOT auto-merged.** — e.g. `gig_worker:divya.chopra59@example.in, cbnexus:9000000111`
5. **Same name 'Karan Chopra' resolves to 2 DIFFERENT people (no shared email/phone between them) - could be the same person or a coincidence. NOT auto-merged.** — e.g. `gig_worker:karan.chopra76@mailtest.example.org, cbnexus:9000000245`
6. **Same name 'Vikram Mehta' resolves to 2 DIFFERENT people (no shared email/phone between them) - could be the same person or a coincidence. NOT auto-merged.** — e.g. `gig_worker:vikram.mehta6@example.com, cbnexus:9000000261`