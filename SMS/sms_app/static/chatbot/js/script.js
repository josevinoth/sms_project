console.log("MY BVM SCRIPT CHECK 123");
console.log("BVM UPDATED SCRIPT LOADED - VERSION 3");

document.addEventListener("DOMContentLoaded", function () {

    const chatbot = document.getElementById("bvmChatWindow");
    const chatToggle = document.getElementById("bvmChatToggle");
    const closeChat = document.getElementById("bvmChatClose");

    const chatBody = document.getElementById("bvmChatBody");
    const userInput = document.getElementById("bvmChatInput");
    const sendButton = document.getElementById("bvmChatSend");

    if (!chatbot || !chatToggle || !closeChat ||
        !chatBody || !userInput || !sendButton) {

        console.error("BVM Chatbot: Required elements not found.");
        return;
    }

    // Default domain
    let selectedDomain = "ems";

    // Open chatbot
    chatToggle.addEventListener("click", function () {
        chatbot.classList.add("active");
        chatToggle.classList.add("is-hidden");
        chatToggle.style.setProperty("display", "none", "important");
    });

    // Close chatbot
    closeChat.addEventListener("click", function () {
        chatbot.classList.remove("active");
        chatToggle.classList.remove("is-hidden");
        chatToggle.style.removeProperty("display");
    });


    // ==========================================
    // DISPLAY CHATBOT MESSAGES AND TABLES
    // ==========================================

    function addMessage(message, type) {

        const div = document.createElement("div");

        console.log("BVM addMessage CALLED:", message);

        div.className = "message " + type;

        // Display normal text and download links.
        function appendTextWithLinks(text) {

            const urlRegex =
                /(Excel|PDF) URL:\s*(https?:\/\/[^\s]+|\/[^\s]+)|URL:\s*(https?:\/\/[^\s]+|\/[^\s]+)/gi;

            let lastIndex = 0;
            let match;

            while ((match = urlRegex.exec(text)) !== null) {

                div.appendChild(
                    document.createTextNode(
                        text.substring(lastIndex, match.index)
                    )
                );

                const link = document.createElement("a");

                const reportType = match[1] || "POD";
                const reportUrl = match[2] || match[3];

                link.href = reportUrl;
                link.textContent = "⬇ Download " + reportType;
                link.className = "report-download-btn";
                link.target = "_blank";
                link.rel = "noopener noreferrer";

                div.appendChild(link);

                lastIndex = urlRegex.lastIndex;
            }

            div.appendChild(
                document.createTextNode(text.substring(lastIndex))
            );
        }


        // Convert Markdown table rows into HTML tables.
        function createTable(rows) {

            const table = document.createElement("table");
            table.className = "chatbot-response-table";

            const thead = document.createElement("thead");
            const tbody = document.createElement("tbody");

            // Create table headings.
            const headers = rows[0]
                .trim()
                .replace(/^\|/, "")
                .replace(/\|$/, "")
                .split("|");

            const headerRow = document.createElement("tr");

            headers.forEach(function (cell) {

                const th = document.createElement("th");

                th.textContent = cell.trim();

                headerRow.appendChild(th);

            });

            thead.appendChild(headerRow);

            // Skip Markdown separator row.
            rows.slice(2).forEach(function (row) {

                const tr = document.createElement("tr");

                const cells = row
                    .trim()
                    .replace(/^\|/, "")
                    .replace(/\|$/, "")
                    .split("|");

                cells.forEach(function (cell) {

                    const td = document.createElement("td");

                    td.textContent = cell.trim().replace(/\\\|/g, "|");

                    tr.appendChild(td);

                });

                tbody.appendChild(tr);

            });

            table.appendChild(thead);
            table.appendChild(tbody);

            const wrapper = document.createElement("div");

            wrapper.className = "chatbot-table-wrapper";

            wrapper.appendChild(table);

            div.appendChild(wrapper);
        }


        // Separate normal text from Markdown tables.
        const lines = String(message).split(/\r?\n/);

let normalText = [];
let tableRows = [];

function flushText() {
    if (normalText.length) {
        appendTextWithLinks(normalText.join("\n"));
        normalText = [];
    }
}

function flushTable() {

    if (tableRows.length >= 2) {

        const headers = tableRows[0]
            .replace(/^\|/, "")
            .replace(/\|$/, "")
            .split("|")
            .map(cell => cell.trim());

        const dataRows = tableRows.slice(2);

        const table = document.createElement("table");
        table.className = "chatbot-response-table";

        const thead = document.createElement("thead");
        const headerRow = document.createElement("tr");

        headers.forEach(function (header) {
            const th = document.createElement("th");
            th.textContent = header;
            headerRow.appendChild(th);
        });

        thead.appendChild(headerRow);
        table.appendChild(thead);

        const tbody = document.createElement("tbody");

        dataRows.forEach(function (row) {

            const values = row
                .replace(/^\|/, "")
                .replace(/\|$/, "")
                .split("|")
                .map(cell => cell.trim().replace(/\\\|/g, "|"));

            const tr = document.createElement("tr");

            values.forEach(function (value) {
                const td = document.createElement("td");
                td.textContent = value;
                tr.appendChild(td);
            });

            tbody.appendChild(tr);
        });

        table.appendChild(tbody);

        const wrapper = document.createElement("div");
        wrapper.className = "chatbot-table-wrapper";
        wrapper.appendChild(table);

        flushText();
        div.appendChild(wrapper);

    } else {
        normalText.push(...tableRows);
    }

    tableRows = [];
}

lines.forEach(function (line) {

    const trimmed = line.trim();

    if (trimmed.startsWith("|") && trimmed.endsWith("|")) {
        tableRows.push(trimmed);
    } else {
        if (tableRows.length) {
            flushTable();
        }

        normalText.push(line);
    }

});

flushTable();
flushText();

        chatBody.appendChild(div);

        chatBody.scrollTop = chatBody.scrollHeight;
    }


    // ==========================================
    // SERVICE SELECTION
    // ==========================================

    const serviceDomains = {
        "EMS": "ems",
        "FMS": "fms",
        "PMS": "pms",
        "TMS": "tms",
        "WMS": "wms",
        "AMS": "ams",
        "SMS": "sms",
        "Reports": "reports"
    };


    // Service welcome messages
    const serviceMessages = {

        "EMS":
            "Welcome to Employee Management System! You can ask about employees and employee information.",

        "FMS":
            "Welcome to Finance Management System! You can ask about finance-related information.",

        "PMS":
            "Welcome to Packaging Management System! You can ask about tasks, applications, timesheets and petty cash.",

        "TMS":
            "Welcome to Transport Management System! You can ask about trips, vehicles, drivers and transport operations.",

        "WMS":
            "Welcome to Warehouse Management System! You can ask about goods, gate-in records and dispatch information.",

        "AMS":
            "Welcome to Asset Management System! You can ask about assets, vendors, customers and claims.",

        "SMS":
            "Welcome to Sales Management System! You can ask about sales-related information.",

        "Reports":
            "Welcome to the Reports Management section! You can request and access POD Reports, Customer Invoice Reports, and Goods Movement / DMR Reports."

    };


    // Service selection event
    document.querySelectorAll("[data-service]").forEach(function (button) {

        button.addEventListener("click", function () {

            const service = button.dataset.service;

            if (!serviceDomains[service]) {
                console.error("Unknown service:", service);
                return;
            }

            selectedDomain = serviceDomains[service];

            console.log("Selected Service:", service);
            console.log("Selected Domain:", selectedDomain);

            addMessage(service, "user-message");

            addMessage(
                serviceMessages[service],
                "bot-message"
            );

        });

    });


    // ==========================================
    // SEND MESSAGE TO DJANGO BACKEND
    // ==========================================

    async function sendMessage() {

        console.log("SEND MESSAGE FUNCTION STARTED");

        const message = userInput.value.trim();

        if (message === "") return;

        addMessage(message, "user-message");

        userInput.value = "";
        sendButton.disabled = true;

        try {

            const response = await fetch("/api/chatbot/chat/", {

                method: "POST",

                headers: {
                    "Content-Type": "application/json"
                },

                body: JSON.stringify({

                    message: message,
                    domain: selectedDomain

                })

            });

            const data = await response.json();

            console.log("API RESPONSE DATA:", data);
            console.log("API REPLY:", data.reply);
            console.log("CHATBOT RAW REPLY:", data.reply);

            if (!response.ok) {

                addMessage(
                    data.reply || data.error || "Something went wrong.",
                    "bot-message"
                );

                return;
            }

            addMessage(
                data.reply || "No response received.",
                "bot-message"
            );

        } catch (error) {

            console.error("Chatbot API Error:", error);

            addMessage(
                "Unable to connect to the server. Please try again.",
                "bot-message"
            );

        } finally {

            sendButton.disabled = false;

        }

    }


    // Send button
    sendButton.addEventListener("click", function () {

        console.log("SEND BUTTON CLICKED");

        sendMessage();

    });


    // Enter key
    userInput.addEventListener("keydown", function (event) {

        if (event.key === "Enter") {

            event.preventDefault();

            sendMessage();

        }

    });

});