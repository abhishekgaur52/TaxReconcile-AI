const API_URL = https://taxreconcile-ai-1.onrender.com;

// ==========================================
// ELEMENTS
// ==========================================

const governmentFile = document.getElementById("governmentFile");
const userFile = document.getElementById("userFile");

const governmentFileName = document.getElementById("governmentFileName");
const userFileName = document.getElementById("userFileName");

const reconcileButton = document.getElementById("reconcileButton");
const downloadButton = document.getElementById("downloadButton");

const loading = document.getElementById("loading");
const errorMessage = document.getElementById("errorMessage");
const resultsSection = document.getElementById("resultsSection");

// ==========================================
// SELECTED FILE DATA
// ==========================================

let governmentFileData = [];
let userFileData = [];

// ==========================================
// FILE SELECTION
// ==========================================

governmentFile.addEventListener("change", async function () {
    clearError();

    if (!this.files.length) {
        governmentFileName.textContent = "No file selected";
        governmentFileData = [];
        return;
    }

    const file = this.files[0];
    governmentFileName.textContent = file.name;

    try {
        governmentFileData = await readPreview(file);
    } catch (error) {
        console.error(error);
        governmentFileData = [];
        showError("Preview unavailable for government file (" + error.message + "). You can still run reconciliation.");
    }
});

userFile.addEventListener("change", async function () {
    clearError();

    if (!this.files.length) {
        userFileName.textContent = "No file selected";
        userFileData = [];
        return;
    }

    const file = this.files[0];
    userFileName.textContent = file.name;

    try {
        userFileData = await readPreview(file);
    } catch (error) {
        console.error(error);
        userFileData = [];
        showError("Preview unavailable for user file (" + error.message + "). You can still run reconciliation.");
    }
});

// ==========================================
// READ EXCEL / CSV
// ==========================================

function readExcelFile(file) {
    return new Promise((resolve, reject) => {
        if (typeof XLSX === "undefined") {
            reject(new Error("Excel library not loaded. Check SheetJS CDN."));
            return;
        }

        const reader = new FileReader();

        reader.onload = function (event) {
            try {
                const data = new Uint8Array(event.target.result);

                const workbook = XLSX.read(data, {
                    type: "array"
                });

                if (!workbook.SheetNames.length) {
                    throw new Error("The selected file contains no sheets.");
                }

                const firstSheet =
                    workbook.Sheets[workbook.SheetNames[0]];

                // Keep the original worksheet row number for source traceability.
                const matrix = XLSX.utils.sheet_to_json(firstSheet, {
                    header: 1,
                    defval: "",
                    raw: false
                });

                const aliases = new Set([
                    "name", "party", "party name", "source", "source name", "information source", "deductor", "deductor name", "payer", "description", "narration", "security name", "scrip", "asset", "counterparty", "entity", "particulars",
                    "date", "transaction date", "txn date", "value date", "date of transaction", "trade date", "sale date", "date of sale", "payment date", "posting date", "date of credit",
                    "amount", "amount paid/credited", "amount paid credited", "gross amount", "value", "transaction amount", "amount (rs)", "amount (₹)", "credit", "sale value", "sale consideration", "proceeds", "income", "reported amount",
                    "type", "transaction type", "nature", "income type", "information description", "transaction nature", "section", "head", "information code", "info code",
                    "tds", "tds amount", "tax deducted", "tax deducted at source", "tds deducted", "withholding", "withholding tax", "tds credit", "category", "asset class", "income category", "asset category"
                ]);

                const cleanHeader = value =>
                    String(value ?? "")
                        .replace(/[_-]/g, " ")
                        .replace(/\s+/g, " ")
                        .trim()
                        .toLowerCase();

                let headerIndex = 0;
                let bestHits = -1;

                for (let i = 0; i < Math.min(15, matrix.length); i++) {
                    const hits = (matrix[i] || [])
                        .filter(value => aliases.has(cleanHeader(value))).length;

                    if (hits > bestHits) {
                        bestHits = hits;
                        headerIndex = i;
                    }
                }

                const headers = (matrix[headerIndex] || []).map((value, index) =>
                    String(value || `Column ${index + 1}`).trim()
                );

                const rows = matrix.slice(headerIndex + 1).map((values, index) => {
                    const record = {
                        __source_row: headerIndex + index + 2
                    };

                    headers.forEach((header, columnIndex) => {
                        record[header] = values[columnIndex] ?? "";
                    });

                    return record;
                }).filter(record =>
                    Object.keys(record).some(key =>
                        key !== "__source_row" &&
                        String(record[key] ?? "").trim() !== ""
                    )
                );

                resolve(rows);

            } catch (error) {
                reject(error);
            }
        };

        reader.onerror = function () {
            reject(new Error("Unable to read the file."));
        };

        reader.readAsArrayBuffer(file);
    });
}

// ==========================================
// PREVIEW READER (CSV / Excel / JSON; PDF has no preview)
// ==========================================

function findRecordArrays(node, found = []) {
    if (Array.isArray(node)) {
        if (
            node.length &&
            node.every(x => x && typeof x === "object" && !Array.isArray(x))
        ) {
            found.push(...node);
        } else {
            node.forEach(item => findRecordArrays(item, found));
        }
    } else if (node && typeof node === "object") {
        Object.values(node).forEach(value =>
            findRecordArrays(value, found)
        );
    }

    return found;
}

function flattenRecord(record) {
    const flat = {};

    Object.entries(record).forEach(([key, value]) => {
        if (value && typeof value === "object" && !Array.isArray(value)) {
            Object.entries(value).forEach(([key2, value2]) => {
                flat[`${key}_${key2}`] = value2;
            });
        } else {
            flat[key] = value;
        }
    });

    return flat;
}

async function readPreview(file) {
    const extension = file.name.split(".").pop().toLowerCase();

    if (extension === "pdf") {
        return [];
    }

    if (extension === "json") {
        const text = await file.text();

        return findRecordArrays(JSON.parse(text)).map((record, index) => ({
            ...flattenRecord(record),
            __source_row: index + 1,
            __source_kind: "JSON record"
        }));
    }

    return readExcelFile(file);
}

// ==========================================
// RECONCILIATION
// ==========================================

reconcileButton.addEventListener("click", async function () {
    clearError();

    if (!governmentFile.files.length) {
        showError("Please select a government file.");
        return;
    }

    if (!userFile.files.length) {
        showError("Please select a user file.");
        return;
    }

    const formData = new FormData();

    formData.append("government_file", governmentFile.files[0]);
    formData.append("user_file", userFile.files[0]);

    setLoading(true);

    try {
        const response = await fetch(`${API_URL}/reconcile`, {
            method: "POST",
            body: formData
        });

        let data;

        try {
            data = await response.json();
        } catch {
            throw new Error("Backend returned an invalid response.");
        }

        if (!response.ok || data.status === "error") {
            const detail = data.details;

            const message =
                data.message ||
                (typeof data.detail === "string" ? data.detail : null) ||
                (typeof detail === "string"
                    ? detail
                    : detail?.message) ||
                "Reconciliation failed.";

            throw new Error(message);
        }

        displayResults(data);

    } catch (error) {
        console.error("Reconciliation Error:", error);

        showError(
            "Failed to process reconciliation: " + error.message
        );

    } finally {
        setLoading(false);
    }
});

// ==========================================
// DISPLAY RESULTS
// ==========================================

function displayResults(data) {
    resultsSection.classList.remove("hidden");

    const summary = data.summary || {};

    setText("comparedGovernmentFile",
        governmentFile.files[0]?.name || "-");

    setText("comparedUserFile",
        userFile.files[0]?.name || "-");

    setText("governmentDataFileName",
        governmentFile.files[0]?.name || "-");

    setText("userDataFileName",
        userFile.files[0]?.name || "-");

    displayFileData(
        governmentFileData,
        "governmentDataHead",
        "governmentDataBody",
        "governmentDataCount"
    );

    displayFileData(
        userFileData,
        "userDataHead",
        "userDataBody",
        "userDataCount"
    );

    setText(
        "reconciliationScore",
        `${summary.reconciliation_score ?? 0}%`
    );

    setText("governmentRecords", summary.government_records ?? 0);
    setText("userRecords", summary.user_records ?? 0);
    setText("matched", summary.matched ?? 0);
    setText("mismatched", summary.mismatched ?? 0);
    setText("missingInUser", summary.missing_in_user ?? 0);
    setText("missingInGovernment", summary.missing_in_government ?? 0);
    setText("totalAnomalies", summary.total_anomalies ?? 0);
    setText("mlAnomalies", summary.ml_anomalies_detected ?? 0);

    window.latestReconciliationResults =
        Array.isArray(data.reconciliation_results)
            ? data.reconciliation_results
            : [];

    displayAnomalies(
        Array.isArray(data.anomalies) ? data.anomalies : [],
        Array.isArray(data.reconciliation_results)
            ? data.reconciliation_results
            : []
    );

    displayMLAnomalies(data.ml_anomalies);

    const correctionPayload = data.corrections;
    let correctionList = [];

    if (Array.isArray(correctionPayload)) {
        correctionList = correctionPayload;
    } else if (
        correctionPayload &&
        Array.isArray(correctionPayload.corrections)
    ) {
        correctionList = correctionPayload.corrections;
    }

    displayCorrections(correctionList);

    displayReconciliationResults(
        Array.isArray(data.reconciliation_results)
            ? data.reconciliation_results
            : []
    );

    setText("dateMismatches", summary.date_mismatches ?? 0);
    setText("tdsIssues", summary.tds_issues ?? 0);
    setText("doubleCounted", summary.double_counted_income ?? 0);
    setText("disputeCount", summary.disputes ?? 0);

    const readiness = document.getElementById("filingReadiness");

    if (readiness) {
        readiness.textContent =
            summary.ready_to_file === true ? "READY" : "REVIEW NEEDED";
    }

    setText(
        "alertRisk",
        `Discrepancy alert risk: ${summary.discrepancy_alert_risk ?? "-"}` +
        (summary.processing_time_seconds != null
            ? ` | processed in ${summary.processing_time_seconds}s`
            : "")
    );

    displayWarnings(Array.isArray(data.warnings) ? data.warnings : []);

    window.latestTaxFindings =
        Array.isArray(data.tax_findings) ? data.tax_findings : [];

    displayTaxFindings(window.latestTaxFindings);
    displayDisputes(data.disputes || {});
    displayReconciledDataset(data.reconciled_dataset || {});

    enhanceResults(summary);

    resultsSection.scrollIntoView({
        behavior: "smooth"
    });
}

// ==========================================
// HELPER: SET TEXT
// ==========================================

function setText(id, value) {
    const element = document.getElementById(id);

    if (element) {
        element.textContent = value;
    }
}

// ==========================================
// DISPLAY ORIGINAL FILE DATA
// ==========================================

function displayFileData(rows, headId, bodyId, countId) {
    const head = document.getElementById(headId);
    const body = document.getElementById(bodyId);
    const count = document.getElementById(countId);

    if (!head || !body || !count) {
        console.error("File data table elements are missing.");
        return;
    }

    head.innerHTML = "";
    body.innerHTML = "";

    if (!Array.isArray(rows) || rows.length === 0) {
        count.textContent = "0 records";

        body.innerHTML = `
            <tr>
                <td colspan="20" class="empty-cell">
                    No records found.
                </td>
            </tr>
        `;
        return;
    }

    count.textContent = `${rows.length} records`;

    const columns = [];

    rows.forEach(row => {
        Object.keys(row)
            .filter(key => !key.startsWith("__source_"))
            .forEach(key => {
                if (!columns.includes(key)) columns.push(key);
            });
    });

    const headerRow = document.createElement("tr");

    columns.forEach(column => {
        const th = document.createElement("th");
        th.textContent = column;
        headerRow.appendChild(th);
    });

    head.appendChild(headerRow);

    rows.forEach(row => {
        const tr = document.createElement("tr");

        columns.forEach(column => {
            const td = document.createElement("td");
            const value = row[column];

            td.textContent =
                value !== undefined && value !== null && value !== ""
                    ? formatTableValue(value)
                    : "-";

            tr.appendChild(td);
        });

        body.appendChild(tr);
    });
}

// ==========================================
// FORMAT FILE DATA
// ==========================================

function formatTableValue(value) {
    if (typeof value === "number") {
        return value.toLocaleString("en-IN");
    }

    return String(value);
}

// ==========================================
// SOURCE TRACEABILITY + SIDE-BY-SIDE COMPARISON
// ==========================================

function normalizedKey(value) {
    return String(value ?? "")
        .toLowerCase()
        .replace(/[^a-z0-9]/g, "");
}

function numericValue(value) {
    if (value === undefined || value === null || value === "") {
        return null;
    }

    let text = String(value).trim();

    const negative =
        text.startsWith("(") && text.endsWith(")");

    text = text
        .replace(/rs\.?|inr|₹|[₹,\s()]/gi, "")
        .replace(/(cr|dr)$/i, "");

    const parsed = Number(text);

    return Number.isFinite(parsed)
        ? (negative ? -parsed : parsed)
        : null;
}

function normalizedDate(value) {
    if (value === undefined || value === null || value === "") {
        return "";
    }

    const text = String(value).trim();

    let match = text.match(/^(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})$/);

    if (match) {
        let year = match[3];

        if (year.length === 2) {
            year = Number(year) >= 70
                ? `19${year}`
                : `20${year}`;
        }

        return `${year}-${String(match[2]).padStart(2, "0")}-${String(match[1]).padStart(2, "0")}`;
    }

    const parsed = new Date(text);

    return Number.isNaN(parsed.getTime())
        ? normalizedKey(text)
        : parsed.toISOString().slice(0, 10);
}

function getField(record, aliases) {
    if (!record) return undefined;

    const keys = Object.keys(record);

    for (const alias of aliases) {
        const found = keys.find(
            key => normalizedKey(key) === normalizedKey(alias)
        );

        if (found && String(record[found] ?? "").trim() !== "") {
            return record[found];
        }
    }

    return undefined;
}

const SOURCE_ALIASES = {
    name: [
        "name", "party", "party name", "source", "source name",
        "information source", "counterparty", "description",
        "narration", "particulars", "broker", "entity",
        "deductor", "deductor name", "payer", "security name",
        "scrip", "asset"
    ],

    amount: [
        "amount", "amount paid/credited", "amount paid credited",
        "transaction amount", "income", "gross amount", "value",
        "amount (rs)", "amount (₹)", "credit", "sale value",
        "sale consideration", "proceeds", "reported amount",
        "credit amount", "debit amount"
    ],

    date: [
        "date", "transaction date", "txn date", "value date",
        "date of transaction", "trade date", "sale date",
        "date of sale", "payment date", "posting date",
        "date of credit", "income date"
    ],

    type: [
        "type", "transaction type", "category", "nature",
        "income type", "information description",
        "transaction nature", "section", "head",
        "information code", "info code", "income head"
    ],

    tds: [
        "tds", "tdsamount", "taxdeducted", "withheldtax"
    ]
};

function findSourceRow(rows, record, side) {
    if (!Array.isArray(rows) || !rows.length || !record) {
        return null;
    }

    const name = record[`${side}_name`] ?? record.name;
    const amount = record[`${side}_amount`] ?? record.amount;
    const date = record[`${side}_date`] ?? record.date;
    const type = record[`${side}_type`] ?? record.type;

    let best = null;
    let bestScore = -1;
    let bestCount = 0;

    rows.forEach(row => {
        let score = 0;

        const rowName = getField(row, SOURCE_ALIASES.name);
        const rowAmount = getField(row, SOURCE_ALIASES.amount);
        const rowDate = getField(row, SOURCE_ALIASES.date);
        const rowType = getField(row, SOURCE_ALIASES.type);

        if (
            name != null &&
            rowName != null &&
            normalizedKey(rowName) === normalizedKey(name)
        ) {
            score += 8;
        }

        if (
            amount != null &&
            rowAmount != null &&
            numericValue(rowAmount) === numericValue(amount)
        ) {
            score += 6;
        }

        if (
            date != null &&
            rowDate != null &&
            normalizedDate(rowDate) === normalizedDate(date)
        ) {
            score += 4;
        }

        if (
            type != null &&
            rowType != null &&
            normalizedKey(rowType) === normalizedKey(type)
        ) {
            score += 2;
        }

        if (score > bestScore) {
            bestScore = score;
            best = row;
            bestCount = 1;
        } else if (score === bestScore && score > 0) {
            bestCount += 1;
        }
    });

    // Require multiple matching fields and a unique best row.
    // Ambiguous locations stay unavailable.
    return best && bestScore >= 12 && bestCount === 1
        ? best
        : null;
}

function sourceLocationMarkup(side, record) {
    const rows = side === "government"
        ? governmentFileData
        : userFileData;

    const file = side === "government"
        ? governmentFile.files[0]
        : userFile.files[0];

    const source = findSourceRow(rows, record, side);

    if (!file || !source) {
        return `
            <div class="trace-source">
                <strong>${side === "government" ? "Government" : "User"} source:</strong>
                Source location unavailable
            </div>
        `;
    }

    const usedColumns = [];

    Object.entries(SOURCE_ALIASES).forEach(([field, aliases]) => {
        const expected =
            record[`${side}_${field}`] ??
            (
                field === "name" ||
                field === "amount" ||
                field === "date" ||
                field === "type"
                    ? record[field]
                    : undefined
            );

        if (
            expected === undefined ||
            expected === null ||
            expected === ""
        ) {
            return;
        }

        const actualKey = Object.keys(source).find(key =>
            aliases.some(
                alias => normalizedKey(alias) === normalizedKey(key)
            )
        );

        if (actualKey && !usedColumns.includes(actualKey)) {
            usedColumns.push(actualKey);
        }
    });

    const rowLabel =
        source.__source_kind === "JSON record"
            ? `Record ${source.__source_row}`
            : `Row ${source.__source_row}`;

    const columns = usedColumns.length
        ? usedColumns.join(", ")
        : "Matched fields not identified";

    return `
        <div class="trace-source">
            <strong>${side === "government" ? "Government" : "User"} source:</strong>
            ${escapeHTML(file.name)} ·
            ${escapeHTML(rowLabel)} ·
            ${escapeHTML(columns)}
        </div>
    `;
}

function sourceLocationText(side, record) {
    const rows = side === "government"
        ? governmentFileData
        : userFileData;

    const file = side === "government"
        ? governmentFile.files[0]
        : userFile.files[0];

    const source = findSourceRow(rows, record, side);

    if (!file || !source) {
        return `${side === "government" ? "GOV" : "USER"}: location unavailable`;
    }

    const rowLabel =
        source.__source_kind === "JSON record"
            ? `record ${source.__source_row}`
            : `row ${source.__source_row}`;

    return `${side === "government" ? "GOV" : "USER"}: ${file.name}, ${rowLabel}`;
}

function comparisonTraceMarkup(record) {
    if (!record) return "";

    const govName = record.government_name ?? record.name ?? "-";
    const userName = record.user_name ?? "-";

    const govAmount = record.government_amount;
    const userAmount = record.user_amount;

    const govDate = record.government_date;
    const userDate = record.user_date;

    const govType = record.government_type;
    const userType = record.user_type;

    const amountDiff =
        numericValue(govAmount) !== null &&
        numericValue(userAmount) !== null
            ? numericValue(govAmount) - numericValue(userAmount)
            : null;

    const hasGov =
        govAmount !== undefined ||
        govDate !== undefined ||
        govName !== "-";

    const hasUser =
        userAmount !== undefined ||
        userDate !== undefined ||
        userName !== "-";

    return `
        <div class="comparison-trace">
            <div class="trace-grid">

                <div class="trace-side gov-side">
                    <span>Government file</span>
                    <strong>${escapeHTML(govName)}</strong>
                    <b>${formatCurrency(govAmount)}</b>
                    <small>
                        ${escapeHTML(govDate ?? "Date: -")} ·
                        ${escapeHTML(govType ?? "Type: -")}
                    </small>
                </div>

                <div class="trace-side user-side">
                    <span>User file</span>
                    <strong>${escapeHTML(userName)}</strong>
                    <b>${formatCurrency(userAmount)}</b>
                    <small>
                        ${escapeHTML(userDate ?? "Date: -")} ·
                        ${escapeHTML(userType ?? "Type: -")}
                    </small>
                </div>

            </div>

            <div class="trace-difference">
                <strong>Difference:</strong>
                ${amountDiff === null ? "Not available" : formatCurrency(amountDiff)}

                ${
                    govDate && userDate &&
                    normalizedKey(govDate) !== normalizedKey(userDate)
                        ? ` · Date: ${escapeHTML(govDate)} vs ${escapeHTML(userDate)}`
                        : ""
                }

                ${
                    govType && userType &&
                    normalizedKey(govType) !== normalizedKey(userType)
                        ? ` · Type: ${escapeHTML(govType)} vs ${escapeHTML(userType)}`
                        : ""
                }
            </div>

            ${hasGov ? sourceLocationMarkup("government", record) : ""}
            ${hasUser ? sourceLocationMarkup("user", record) : ""}
        </div>
    `;
}

function findRelatedResult(item, results, status = null, used = new Set()) {
    if (!Array.isArray(results)) return null;

    const name =
        item?.government_name ||
        item?.user_name ||
        item?.name ||
        item?.record?.government_name ||
        item?.record?.user_name;

    if (name) {
        return results.find(result =>
            !used.has(result) &&
            (!status || result.status === status) &&
            [
                result.government_name,
                result.user_name
            ].some(value =>
                normalizedKey(value) === normalizedKey(name)
            )
        ) || null;
    }

    return results.find(result =>
        !used.has(result) &&
        (!status || result.status === status)
    ) || null;
}

// ==========================================
// RULE-BASED ANOMALIES
// ==========================================

function displayAnomalies(anomalies, reconciliationResults = []) {
    const container = document.getElementById("anomaliesContainer");
    const count = document.getElementById("anomalyCount");

    if (!container || !count) return;

    count.textContent = anomalies.length;
    container.innerHTML = "";

    if (!anomalies.length) {
        container.textContent = "No anomalies detected.";
        return;
    }

    const used = new Set();

    anomalies.forEach(anomaly => {
        const item = document.createElement("div");
        item.className = "anomaly-item";

        const status = anomaly.status || "UNKNOWN";
        const reason = anomaly.reason || "No reason provided";

        const linked = findRelatedResult(
            anomaly.record || anomaly.details || anomaly,
            reconciliationResults,
            status,
            used
        );

        if (linked) used.add(linked);

        item.innerHTML = `
            <h4>${escapeHTML(anomaly.type || "ANOMALY")}</h4>

            <span class="status-badge status-anomaly">
                ${escapeHTML(status)}
            </span>

            <p>
                <strong>Issue:</strong>
                ${escapeHTML(reason)}
            </p>

            ${
                linked
                    ? comparisonTraceMarkup(linked)
                    : `<p class="trace-unavailable">Record-level comparison was not included in the backend response.</p>`
            }
        `;

        container.appendChild(item);
    });
}

// ==========================================
// ML ANOMALIES
// ==========================================

function displayMLAnomalies(mlData) {
    const container =
        document.getElementById("mlAnomaliesContainer");

    const count =
        document.getElementById("mlAnomalyCount");

    if (!container || !count) return;

    if (!mlData || mlData.status !== "success") {
        count.textContent = "0";

        container.textContent =
            mlData?.message ||
            "ML anomaly detection was skipped.";

        return;
    }

    const anomalies = (
        Array.isArray(mlData.results) ? mlData.results : []
    ).filter(item => item.ml_status === "ANOMALY");

    count.textContent = anomalies.length;
    container.innerHTML = "";

    if (anomalies.length === 0) {
        container.textContent = "No ML anomalies detected.";
        return;
    }

    anomalies.forEach(anomaly => {
        const item = document.createElement("div");
        item.className = "ml-anomaly-item";

        item.innerHTML = `
            <div class="ml-anomaly-top">
                <div>
                    <h4>
                        ${escapeHTML(anomaly.name || "Unknown")}
                    </h4>

                    <span class="status-badge status-anomaly">
                        ANOMALY
                    </span>
                </div>

                <strong class="big-amount">
                    ₹${formatNumber(anomaly.amount)}
                </strong>
            </div>

            <div class="ml-details">
                <div>
                    <span>Type</span>
                    <strong>${escapeHTML(anomaly.type || "-")}</strong>
                </div>

                <div>
                    <span>Amount Deviation</span>
                    <strong>${escapeHTML(anomaly.amount_deviation ?? "-")}</strong>
                </div>

                <div>
                    <span>ML Anomaly Score</span>
                    <strong>${escapeHTML(anomaly.ml_anomaly_score ?? "-")}</strong>
                </div>
            </div>

            ${
                comparisonTraceMarkup(
                    findRelatedResult(
                        anomaly,
                        window.latestReconciliationResults || [],
                        null
                    ) || {
                        user_name: anomaly.name,
                        user_amount: anomaly.amount,
                        user_date: anomaly.date,
                        user_type: anomaly.type,
                        status: "ML_ANOMALY"
                    }
                )
            }
        `;

        container.appendChild(item);
    });
}

// ==========================================
// CORRECTIONS
// ==========================================

function displayCorrections(corrections) {
    const container =
        document.getElementById("correctionsContainer");

    const count =
        document.getElementById("correctionCount");

    if (!container || !count) return;

    if (!Array.isArray(corrections)) {
        corrections = [];
    }

    count.textContent = corrections.length;
    container.innerHTML = "";

    if (corrections.length === 0) {
        container.textContent = "No corrections required.";
        return;
    }

    corrections.forEach(correction => {
        const item = document.createElement("div");
        item.className = "correction-item";

        const priority = correction.priority || "UNKNOWN";

        const correctionStatus = ({
            AMOUNT_MISMATCH: "MISMATCH",
            DATE_MISMATCH: "DATE_MISMATCH",
            TDS_MISMATCH: "TDS_MISMATCH",
            PARTIAL_MATCH_REVIEW: "PARTIAL_MATCH",
            MISSING_USER_RECORD: "MISSING_IN_USER",
            MISSING_GOVERNMENT_RECORD: "MISSING_IN_GOVERNMENT"
        })[correction.correction_type];

        const linkedCorrection = findRelatedResult(
            correction,
            window.latestReconciliationResults || [],
            correctionStatus
        );

        const traceRecord = linkedCorrection || correction;

        item.innerHTML = `
            <h4>
                ${escapeHTML(correction.correction_type || "CORRECTION")}
            </h4>

            <p>
                <strong>Priority:</strong>
                <span class="priority-${escapeHTML(priority.toLowerCase())}">
                    ${escapeHTML(priority)}
                </span>
            </p>

            <p>
                <strong>Name:</strong>
                ${escapeHTML(
                    correction.name ||
                    correction.government_name ||
                    "-"
                )}
            </p>

            <p>
                <strong>Action:</strong>
                ${escapeHTML(
                    correction.action ||
                    correction.recommendation ||
                    "-"
                )}
            </p>

            <p>
                <strong>Amount:</strong>
                ${escapeHTML(
                    correction.amount ??
                    correction.government_amount ??
                    "-"
                )}
            </p>

            <p>
                <strong>Difference:</strong>
                ${escapeHTML(correction.difference ?? "-")}
            </p>

            <p>
                <strong>Date:</strong>
                ${escapeHTML(
                    correction.date ??
                    correction.government_date ??
                    correction.user_date ??
                    "-"
                )}
            </p>

            ${comparisonTraceMarkup(traceRecord)}
        `;

        container.appendChild(item);
    });
}

// ==========================================
// RECONCILIATION TABLE
// ==========================================

function displayReconciliationResults(results) {
    const table = document.getElementById("resultsTable");
    const count = document.getElementById("reconciliationCount");

    if (!table || !count) return;

    table.innerHTML = "";

    count.textContent = `${results.length} records`;

    if (!Array.isArray(results) || results.length === 0) {
        table.innerHTML = `
            <tr>
                <td colspan="8" class="empty-cell">
                    No reconciliation results returned by backend.
                </td>
            </tr>
        `;
        return;
    }

    results.forEach(result => {
        const row = document.createElement("tr");
        const status = result.status || "";

        let statusClass = "status-missing";

        if (status === "MATCH") {
            statusClass = "status-match";
        } else if (status === "MISMATCH") {
            statusClass = "status-mismatch";
        } else if (
            status === "PARTIAL_MATCH" ||
            status === "DATE_MISMATCH" ||
            status === "TDS_MISMATCH"
        ) {
            statusClass = "status-partial";
        }

        row.innerHTML = `
            <td>
                ${escapeHTML(result.government_name || "-")}
            </td>

            <td>
                ${escapeHTML(result.user_name || "-")}
            </td>

            <td>
                ${formatCurrency(result.government_amount)}
            </td>

            <td>
                ${formatCurrency(result.user_amount)}
            </td>

            <td>
                ${escapeHTML(
                    result.government_type ||
                    result.user_type ||
                    "-"
                )}
            </td>

            <td>
                ${
                    result.final_score !== undefined &&
                    result.final_score !== null
                        ? escapeHTML(result.final_score) + "%"
                        : "-"
                }
            </td>

            <td>
                <span class="status-badge ${statusClass}">
                    ${escapeHTML(status)}
                </span>
            </td>

            <td>
                ${escapeHTML(
                    (
                        Array.isArray(result.issues) && result.issues.length
                            ? result.issues.join(", ")
                            : "-"
                    ) +
                    (result.match_note
                        ? " | " + result.match_note
                        : "")
                )}

                <div class="table-source">
                    ${escapeHTML(sourceLocationText("government", result))}
                    <br>
                    ${escapeHTML(sourceLocationText("user", result))}
                </div>
            </td>
        `;

        table.appendChild(row);
    });
}

// ==========================================
// DOWNLOAD CORRECTION FILE
// ==========================================

async function downloadFromBackend(path, filename) {
    clearError();

    try {
        const response = await fetch(`${API_URL}${path}`);

        if (!response.ok) {
            let message = "The file could not be downloaded.";

            try {
                const errorData = await response.json();

                message =
                    errorData.detail ||
                    errorData.message ||
                    message;

            } catch {
                // Keep default message.
            }

            throw new Error(message);
        }

        const blob = await response.blob();
        const url = URL.createObjectURL(blob);

        const link = document.createElement("a");
        link.href = url;
        link.download = filename;

        document.body.appendChild(link);
        link.click();
        link.remove();

        URL.revokeObjectURL(url);

    } catch (error) {
        console.error("Download Error:", error);
        showError(error.message);
    }
}

function bindDownload(buttonId, path, filename) {
    const button = document.getElementById(buttonId);

    if (button) {
        button.addEventListener("click", () =>
            downloadFromBackend(path, filename)
        );
    }
}

bindDownload(
    "downloadButton",
    "/download-corrections",
    "tax_corrections.xlsx"
);

bindDownload(
    "downloadDisputeButton",
    "/download-dispute?format=json",
    "dispute_feedback.json"
);

bindDownload(
    "downloadDisputeExcelButton",
    "/download-dispute?format=xlsx",
    "dispute_feedback.xlsx"
);

bindDownload(
    "downloadReconciledButton",
    "/download-reconciled",
    "reconciled_dataset.xlsx"
);

// ==========================================
// WARNINGS
// ==========================================

function displayWarnings(warnings) {
    const box = document.getElementById("warningsContainer");

    if (!box) return;

    box.innerHTML = "";

    if (!warnings.length) {
        box.classList.add("hidden");
        return;
    }

    const list = document.createElement("ul");

    warnings.forEach(warning => {
        const li = document.createElement("li");
        li.textContent = warning;
        list.appendChild(li);
    });

    box.appendChild(list);
    box.classList.remove("hidden");
}

// ==========================================
// TAX FINDINGS
// ==========================================

function displayTaxFindings(findings) {
    const container = document.getElementById("findingsContainer");
    const count = document.getElementById("findingCount");

    if (!container || !count) return;

    count.textContent = findings.length;
    container.innerHTML = "";

    if (!findings.length) {
        container.textContent = "No findings.";
        return;
    }

    findings.forEach(finding => {
        const item = document.createElement("div");
        item.className = "finding-item";

        const severity = (finding.severity || "LOW").toLowerCase();

        item.innerHTML = `
            <h4>
                ${escapeHTML((finding.type || "").replace(/_/g, " "))}
            </h4>

            <p>
                <strong>Severity:</strong>
                <span class="severity-${escapeHTML(severity)}">
                    ${escapeHTML(finding.severity || "-")}
                </span>
            </p>

            <p>${escapeHTML(finding.description || "")}</p>

            ${
                Number.isInteger(finding.result_index) &&
                window.latestReconciliationResults?.[finding.result_index]
                    ? comparisonTraceMarkup(
                        window.latestReconciliationResults[finding.result_index]
                    )
                    : ""
            }
        `;

        container.appendChild(item);
    });
}

// ==========================================
// DISPUTES + TAXPAYER ACTIONS
// ==========================================

function disputeTraceMarkup(findingId) {
    const finding = (window.latestTaxFindings || []).find(
        item => item.finding_id === findingId
    );

    const result =
        finding &&
        window.latestReconciliationResults?.[finding.result_index];

    return result
        ? comparisonTraceMarkup(result)
        : `<p class="trace-unavailable">Source comparison unavailable for this dispute.</p>`;
}

function displayDisputes(disputes) {
    const container = document.getElementById("disputesContainer");
    const count = document.getElementById("disputeItemCount");

    if (!container || !count) return;

    const items = Array.isArray(disputes.disputes)
        ? disputes.disputes
        : [];

    const actions = Array.isArray(disputes.taxpayer_actions)
        ? disputes.taxpayer_actions
        : [];

    count.textContent = items.length + actions.length;
    container.innerHTML = "";

    if (!items.length && !actions.length) {
        container.textContent = "No disputes or actions required.";
        return;
    }

    if (items.length) {
        const heading = document.createElement("h3");
        heading.className = "subheading";
        heading.textContent = "Disputes against government records";
        container.appendChild(heading);
    }

    items.forEach(dispute => {
        const item = document.createElement("div");
        item.className = "finding-item";

        const evidence = (dispute.evidence_required || [])
            .map(e => `<li>${escapeHTML(e)}</li>`)
            .join("");

        item.innerHTML = `
            <h4>
                ${escapeHTML(dispute.dispute_id)} -
                ${escapeHTML((dispute.category || "").replace(/_/g, " "))}
            </h4>

            <p>${escapeHTML(dispute.reason || "")}</p>

            <p>
                <strong>Government value:</strong>
                ${escapeHTML(dispute.reported_value ?? "-")}
                &nbsp;|&nbsp;
                <strong>Your value:</strong>
                ${escapeHTML(dispute.claimed_value ?? "-")}
            </p>

            <p>
                <strong>Requested action:</strong>
                ${escapeHTML(dispute.requested_action || "-")}
            </p>

            <p><strong>Evidence to attach:</strong></p>
            <ul>${evidence}</ul>

            ${disputeTraceMarkup(dispute.finding_id)}
        `;

        container.appendChild(item);
    });

    if (actions.length) {
        const heading = document.createElement("h3");
        heading.className = "subheading";
        heading.textContent = "Actions for the taxpayer";
        container.appendChild(heading);
    }

    actions.forEach(action => {
        const item = document.createElement("div");
        item.className = "finding-item";

        const options = (action.options || [])
            .map(o => `<li>${escapeHTML(o)}</li>`)
            .join("");

        item.innerHTML = `
            <h4>
                ${escapeHTML(action.action_id)} -
                ${escapeHTML((action.category || "").replace(/_/g, " "))}
            </h4>

            <p>${escapeHTML(action.description || "")}</p>

            <p>
                <strong>Recommended:</strong>
                ${escapeHTML(action.recommended_action || "-")}
            </p>

            ${options ? `<ul>${options}</ul>` : ""}

            ${disputeTraceMarkup(action.finding_id)}
        `;

        container.appendChild(item);
    });
}

// ==========================================
// RECONCILED DATASET
// ==========================================

function displayReconciledDataset(dataset) {
    const table = document.getElementById("reconciledTable");
    const count = document.getElementById("reconciledCount");

    if (!table || !count) return;

    const rows = Array.isArray(dataset.rows) ? dataset.rows : [];
    const summary = dataset.summary || {};

    count.textContent = `${rows.length} records`;
    table.innerHTML = "";

    setText(
        "reconciledSummary",
        rows.length
            ? `Total reconciled income ${formatCurrency(summary.total_reconciled_income)}` +
              ` | TDS credit ${formatCurrency(summary.total_tds_credit)}` +
              ` | ${summary.filing_ready_rows ?? 0} ready, ` +
              `${summary.needs_review_rows ?? 0} need review`
            : "No reconciled records."
    );

    if (!rows.length) {
        table.innerHTML = `
            <tr>
                <td colspan="8" class="empty-cell">
                    No reconciled records returned by backend.
                </td>
            </tr>
        `;
        return;
    }

    rows.forEach(row => {
        const tr = document.createElement("tr");

        tr.innerHTML = `
            <td>${escapeHTML(row.name || "-")}</td>
            <td>${escapeHTML(row.date || "-")}</td>
            <td>${escapeHTML(row.type || "-")}</td>
            <td>${formatCurrency(row.reconciled_amount)}</td>
            <td>${escapeHTML((row.amount_basis || "").replace(/_/g, " "))}</td>
            <td>${formatCurrency(row.tds_credit)}</td>
            <td>${escapeHTML(row.schedule_hint || "-")}</td>
            <td>
                <span class="status-badge ${row.filing_ready ? "ready-yes" : "ready-no"}">
                    ${row.filing_ready ? "YES" : "NO"}
                </span>
            </td>
        `;

        table.appendChild(tr);
    });
}

// ==========================================
// LOADING
// ==========================================

function setLoading(isLoading) {
    if (isLoading) {
        loading.classList.remove("hidden");
        reconcileButton.disabled = true;
        reconcileButton.textContent = "Processing...";
    } else {
        loading.classList.add("hidden");
        reconcileButton.disabled = false;
        reconcileButton.textContent = "Start Reconciliation";
    }
}

// ==========================================
// ERROR
// ==========================================

function showError(message) {
    errorMessage.textContent = message;
    errorMessage.classList.remove("hidden");
}

function clearError() {
    errorMessage.textContent = "";
    errorMessage.classList.add("hidden");
}

// ==========================================
// HELPERS
// ==========================================

function formatNumber(value) {
    if (
        value === undefined ||
        value === null ||
        value === ""
    ) {
        return "-";
    }

    const number = Number(value);

    return Number.isFinite(number)
        ? number.toLocaleString("en-IN")
        : String(value);
}

function formatCurrency(value) {
    if (
        value === undefined ||
        value === null ||
        value === ""
    ) {
        return "-";
    }

    const number = Number(value);

    return Number.isFinite(number)
        ? "₹" + number.toLocaleString("en-IN")
        : String(value);
}

function escapeHTML(value) {
    if (value === undefined || value === null) {
        return "";
    }

    return String(value)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#039;");
}

// ==========================================
// DASHBOARD UI (redesign layer - presentation only)
// ==========================================

// ---------- Theme ----------
(function initThemeToggle() {
    const toggle = document.getElementById("themeToggle");
    if (!toggle) return;

    toggle.addEventListener("click", function () {
        const next =
            document.documentElement.getAttribute("data-theme") === "dark"
                ? "light"
                : "dark";

        document.documentElement.setAttribute("data-theme", next);

        try {
            localStorage.setItem("tr-theme", next);
        } catch (e) {
            // storage may be blocked; theme still applies for this session
        }
    });
})();

// ---------- Backend status badge (uses the existing /health endpoint) ----------
(async function checkBackend() {
    const box = document.getElementById("backendStatus");
    const text = document.getElementById("backendStatusText");

    if (!box || !text) return;

    try {
        const response = await fetch(`${API_URL}/health`);

        if (!response.ok) {
            throw new Error("bad status");
        }

        box.classList.add("ok");
        text.textContent = "Backend Ready";

    } catch (e) {
        box.classList.add("down");
        text.textContent = "Backend offline";
    }
})();

// ---------- Upload zones: highlight selected files, drag & drop ----------
function refreshUploadState() {
    const gov = governmentFile.files.length > 0;
    const usr = userFile.files.length > 0;

    document.getElementById("zoneGov").classList.toggle("has-file", gov);
    document.getElementById("zoneUser").classList.toggle("has-file", usr);
    document.getElementById("spread").classList.toggle("ready", gov && usr);
}

[governmentFile, userFile].forEach(input => {
    input.addEventListener("change", refreshUploadState);
});

[["zoneGov", governmentFile], ["zoneUser", userFile]].forEach(([zoneId, input]) => {
    const zone = document.getElementById(zoneId);

    ["dragenter", "dragover"].forEach(evt =>
        zone.addEventListener(evt, e => {
            e.preventDefault();
            zone.classList.add("drag");
        })
    );

    zone.addEventListener("dragleave", () =>
        zone.classList.remove("drag")
    );

    zone.addEventListener("drop", e => {
        e.preventDefault();
        zone.classList.remove("drag");

        const files = e.dataTransfer && e.dataTransfer.files;

        if (files && files.length) {
            input.files = files;

            // Fires the existing change handler (filename + preview).
            input.dispatchEvent(new Event("change"));
        }
    });
});

// ---------- Tabs ----------
const tabButtons = Array.from(
    document.querySelectorAll(".tabs [role='tab']")
);

function activateTab(name, focus) {
    tabButtons.forEach(btn => {
        const active = btn.dataset.tab === name;

        btn.setAttribute(
            "aria-selected",
            active ? "true" : "false"
        );

        btn.tabIndex = active ? 0 : -1;

        const panel = document.getElementById(
            btn.getAttribute("aria-controls")
        );

        if (panel) {
            panel.hidden = !active;
        }

        if (active && focus) {
            btn.focus();
        }
    });
}

tabButtons.forEach((btn, index) => {
    btn.addEventListener("click", () =>
        activateTab(btn.dataset.tab)
    );

    btn.addEventListener("keydown", e => {
        let target = null;

        if (e.key === "ArrowRight") {
            target = (index + 1) % tabButtons.length;
        }

        if (e.key === "ArrowLeft") {
            target = (index - 1 + tabButtons.length) % tabButtons.length;
        }

        if (e.key === "Home") {
            target = 0;
        }

        if (e.key === "End") {
            target = tabButtons.length - 1;
        }

        if (target !== null) {
            e.preventDefault();

            activateTab(
                tabButtons[target].dataset.tab,
                true
            );
        }
    });
});

// ---------- Status bar, verdict, score colours ----------
function renderStatusBar(summary) {
    const bar = document.getElementById("bar");
    const legend = document.getElementById("legend");
    const title = document.getElementById("tieTitle");

    if (!bar || !legend) return;

    const parts = [
        {
            label: "Matched",
            value: Number(summary.matched) || 0,
            color: "c-green"
        },
        {
            label: "Mismatched",
            value: Number(summary.mismatched) || 0,
            color: "c-red"
        },
        {
            label: "Missing in user records",
            value: Number(summary.missing_in_user) || 0,
            color: "c-amber"
        },
        {
            label: "Missing in government data",
            value: Number(summary.missing_in_government) || 0,
            color: "c-blue"
        }
    ];

    const total = parts.reduce(
        (sum, p) => sum + p.value,
        0
    );

    bar.innerHTML = "";
    legend.innerHTML = "";

    if (title) {
        title.textContent = total
            ? `${parts[0].value} of ${total} entries tie out`
            : "No entries to compare";
    }

    parts.forEach(part => {
        const li = document.createElement("li");
        li.className = part.color;

        li.innerHTML =
            `<span class="dot"></span><span>${escapeHTML(part.label)}: <strong>${part.value}</strong></span>`;

        legend.appendChild(li);

        if (!part.value || !total) return;

        const seg = document.createElement("i");
        seg.className = part.color;
        seg.title = `${part.label}: ${part.value}`;

        bar.appendChild(seg);

        requestAnimationFrame(() => {
            seg.style.width = `${(part.value / total) * 100}%`;
        });
    });
}

function enhanceResults(summary) {
    renderStatusBar(summary);

    const ready = summary.ready_to_file === true;

    setText(
        "verdict",
        ready ? "Ready to file" : "Review needed before filing"
    );

    setText(
        "verdictSub",
        `${summary.matched ?? 0} matched, ${summary.mismatched ?? 0} mismatched, ` +
        `${(summary.missing_in_user ?? 0) + (summary.missing_in_government ?? 0)} missing, ` +
        `${summary.total_anomalies ?? 0} anomalies.`
    );

    const readiness = document.getElementById("filingReadiness");

    if (readiness) {
        readiness.classList.toggle("bad", !ready);
    }

    const scoreEl = document.getElementById("reconciliationScore");

    if (scoreEl) {
        const score = Number(summary.reconciliation_score);

        scoreEl.classList.toggle(
            "bad",
            Number.isFinite(score) && score < 60
        );

        scoreEl.classList.toggle(
            "warn",
            Number.isFinite(score) && score >= 60 && score < 85
        );
    }

    activateTab("details");
}