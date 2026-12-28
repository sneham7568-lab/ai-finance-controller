# Screenshots to capture

The seven full-window screenshots below must be taken from your own running app. They are not generated, so the README links to them but they are not in the repository until you add them.

Setup: `streamlit run app.py`, open Data Upload, upload `data/payments_2000.csv`, `data/bank_2000.csv` and `data/answer_key_2000.csv`, click **Run reconciliation**, then capture each page (Windows: Win + Shift + S, drag over the browser window, save as PNG here).

| File name | Page to show |
|---|---|
| `dashboard.png` | Dashboard, after the run |
| `data_upload.png` | Data Upload, with the three files loaded and the rules panel visible |
| `reconciliation.png` | Reconciliation, AI proposals tab |
| `match_results.png` | Match Results |
| `exceptions.png` | Exceptions, with the Review an exception panel open |
| `validation_centre.png` | Validation Centre, Verification checks tab |
| `certification.png` | Certification (this is the final report page; also useful: Reports) |

`components/` holds renders of the app's own HTML and JavaScript graphs, produced headlessly in Chromium from the code in `about/`. They are not full Streamlit windows.
