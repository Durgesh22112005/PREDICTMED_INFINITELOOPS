# Do this Phase 1 test in order

These are **synthetic software-test records only**. They are not real people or clinical guidance. Do not use them for patient care.

Open the app at [http://localhost:5173/login](http://localhost:5173/login). The CSV files are in this folder.

## 1. Sign in as ADMIN

Use the ADMIN email and password provided in chat.

## 2. Create the three test accounts

1. In the left menu, open **Team accounts**.
2. Click **Create user**.
3. Create one account with role **CLINICAL_REVIEWER**.
4. Repeat for **CARE_MANAGER** and **DATA_ANALYST**.
5. Give each account a unique email and a password at least 12 characters long. Keep these credentials so you can sign in as each role later.

## 3. Add the five test patients

1. Open `patient-registration-inputs.csv` in a spreadsheet or text editor.
2. In PredictMed, open **Patient records**, then click **Register patient**.
3. Enter the four values from the first CSV row: `patient_reference`, `age`, `sex`, and `ckd_stage`.
4. Click **Create patient record**.
5. Repeat for all five rows.

**Do not upload this patient file.** The application currently registers patients one at a time; it has no patient CSV import endpoint.

## 4. Give the reviewer and care manager access

For each of the five patients:

1. Open the patient record.
2. Find **Patient assignments**.
3. Choose the Clinical Reviewer account and click **Assign patient**.
4. Choose the Care Manager account and click **Assign patient**.

The ADMIN can already view every patient. You may also assign the Data Analyst to a patient for the restriction check in step 7; assignment does not grant analysts patient-page access in Phase 1.

## 5. Upload the valid lab CSV

1. Open **CSV ingestion**.
2. Choose `laboratory-observations-valid.csv` and click **Upload and validate**.
3. Open **Batch history** and select the new batch.
4. Expected result: **20 total, 20 accepted, 0 failed**.

## 6. Upload the error-check CSV

1. Return to **CSV ingestion**.
2. Choose `laboratory-observations-with-errors.csv` and upload it.
3. Open its batch details.
4. Expected result: **4 total, 1 accepted, 3 failed**. The failed rows should show the unsupported unit, unknown patient reference, and invalid numeric value. One failed row may show more than one error.

## 7. Sign in to check each role

Sign out, then sign in with each account you created:

| Account | What to check |
|---|---|
| **CLINICAL_REVIEWER** | Assigned patients appear. Patient history is readable. Diagnosis and lab entry, CSV ingestion, and batch history are available. User management is not. |
| **CARE_MANAGER** | Assigned patients appear. Patient registration and patient history are available. Lab history is read-only. Diagnosis entry, CSV ingestion, and batch history are not available. |
| **DATA_ANALYST** | Dashboard and profile are available. Patient and lab pages are restricted, even if you assigned a patient in step 4. Phase 1 does not include analyst analytics screens. |

## Files in this folder

- `patient-registration-inputs.csv` — enter these five rows manually in the patient form.
- `laboratory-observations-valid.csv` — upload after registering all five patients.
- `laboratory-observations-with-errors.csv` — upload to test the row-error report.
