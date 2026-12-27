console.log("MY BVM SCRIPT CHECK 123");
console.log("BVM UPDATED SCRIPT LOADED - VERSION 2");

document.addEventListener("DOMContentLoaded", function () {

    const chatbot = document.getElementById("bvmChatWindow");
    const chatToggle = document.getElementById("bvmChatToggle");
    const closeChat = document.getElementById("bvmChatClose");
    const historyBtn = document.getElementById("bvmChatHistoryBtn");
    const newChatBtn = document.getElementById("bvmNewChatBtn");
    const historyPanel = document.getElementById("bvmChatHistoryPanel");
    const historyClose = document.getElementById("bvmHistoryClose");
    const historyList = document.getElementById("bvmHistoryList");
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
    let currentConversationId = null;
    // Store the original welcome screen for New Chat
    const initialChatBodyHTML = chatBody.innerHTML;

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

    // Add message to chat
function addMessage(message, type, exportData = null) {

    const div = document.createElement("div");

    console.log("BVM addMessage CALLED:", message);

    div.className = "message " + type;
    function addExportButton() {

    if (
        type !== "bot-message" ||
        !exportData ||
        !exportData.headers ||
        !exportData.rows ||
        exportData.rows.length === 0
    ) {
        return;
    }

    const exportButton = document.createElement("button");

    exportButton.type = "button";
    exportButton.className = "chatbot-export-btn";
    exportButton.textContent = "📥 Export CSV";

    exportButton.addEventListener("click", function () {

        const escapeCSV = value => {
            let text = String(value ?? "");

            // Prevent spreadsheet formula injection
            if (/^[=+\-@\t\r]/.test(text)) {
                text = "'" + text;
            }

            return '"' + text.replace(/"/g, '""') + '"';
        };

        const csvRows = [
            exportData.headers,
            ...exportData.rows
        ];

        const csvContent = "\uFEFF" +
            csvRows.map(row =>
                row.map(escapeCSV).join(",")
            ).join("\r\n");

        const blob = new Blob(
            [csvContent],
            { type: "text/csv;charset=utf-8;" }
        );

        const url = URL.createObjectURL(blob);

        const link = document.createElement("a");

        link.href = url;
        link.download = "latest_trips.csv";

        document.body.appendChild(link);
        link.click();
        document.body.removeChild(link);

        URL.revokeObjectURL(url);
    });

    div.appendChild(exportButton);
}

    const urlRegex = /(Excel|PDF) URL:\s*(https?:\/\/[^\s]+|\/[^\s]+)|URL:\s*(https?:\/\/[^\s]+|\/[^\s]+)/gi;

    function appendTextWithLinks(container, text) {

        let lastIndex = 0;
        let match;

        urlRegex.lastIndex = 0;

        while ((match = urlRegex.exec(text)) !== null) {

            container.appendChild(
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

            container.appendChild(link);

            lastIndex = urlRegex.lastIndex;
        }

        container.appendChild(
            document.createTextNode(text.substring(lastIndex))
        );
    }

    function createTable(headers, rows) {

        const table = document.createElement("table");
        table.className = "chatbot-table";

        const thead = document.createElement("thead");
        const tbody = document.createElement("tbody");

        const headerRow = document.createElement("tr");

        headers.forEach(header => {
            const th = document.createElement("th");
            th.textContent = header;
            headerRow.appendChild(th);
        });

        thead.appendChild(headerRow);

        rows.forEach(values => {

            const row = document.createElement("tr");

            values.forEach(value => {
                const td = document.createElement("td");
                td.textContent = value.trim().replace(/\\\|/g, "|");
                row.appendChild(td);
            });

            tbody.appendChild(row);
        });

        table.appendChild(thead);
        table.appendChild(tbody);

        const wrapper = document.createElement("div");
        wrapper.className = "chatbot-table-wrapper";
        wrapper.appendChild(table);

        div.appendChild(wrapper);
    }

    // Detect numbered trip records
    const tripRegex =
        /(\d+)\.\s+Trip Number:\s*(.*?)\s+Driver:\s*(.*?)\s+Vehicle:\s*(.*?)\s+Departure Date:\s*(.*?)\s+From:\s*(.*?)\s+To:\s*(.*?)(?=\s+\d+\.\s+Trip Number:|$)/gs;

    const tripMatches = [...message.matchAll(tripRegex)];

    if (tripMatches.length > 0) {

        const firstTripIndex = tripMatches[0].index;

        const heading = message.substring(0, firstTripIndex).trim();

        if (heading) {
            appendTextWithLinks(div, heading + "\n");
        }

        const headers = [
            "S.No.",
            "Trip Number",
            "Driver",
            "Vehicle",
            "Departure Date",
            "From",
            "To"
        ];

        const rows = tripMatches.map(match => [
            match[1],
            match[2],
            match[3],
            match[4],
            match[5],
            match[6],
            match[7].trim()
        ]);

        createTable(headers, rows);

addExportButton();

chatBody.appendChild(div);
        chatBody.scrollTop = chatBody.scrollHeight;

        return;
    }

    // Existing Markdown table handling
    const lines = message.split("\n");

    let i = 0;

    while (i < lines.length) {

        if (
            lines[i].trim().startsWith("|") &&
            i + 1 < lines.length &&
            /^\s*\|?[\s:|-]+\|?\s*$/.test(lines[i + 1])
        ) {

            const headers = lines[i]
                .trim()
                .replace(/^\|/, "")
                .replace(/\|$/, "")
                .split("|")
                .map(header => header.trim());

            const rows = [];

            i += 2;

            while (
                i < lines.length &&
                lines[i].trim().startsWith("|")
            ) {

                const values = lines[i]
                    .trim()
                    .replace(/^\|/, "")
                    .replace(/\|$/, "")
                    .split("|")
                    .map(value => value.trim());

                rows.push(values);

                i++;
            }

            createTable(headers, rows);

        } else {

            appendTextWithLinks(
                div,
                lines[i] + (i < lines.length - 1 ? "\n" : "")
            );

            i++;
        }
    }

    addExportButton();

chatBody.appendChild(div);
chatBody.scrollTop = chatBody.scrollHeight;
}

    // Load previous chat history from database
    async function loadChatHistory() {

        console.log("LOAD CHAT HISTORY FUNCTION STARTED");

        try {
            const response = await fetch("/api/chatbot/history/", {
                method: "GET",
                credentials: "same-origin"
            });

            if (!response.ok) {
                console.error("History API error:", response.status);
                return;
            }


// Handle streaming and normal JSON responses
const contentType = response.headers.get("content-type") || "";

if (contentType.includes("application/x-ndjson")) {

    if (!response.ok) {
        addMessage(
            "Unable to process the streaming response.",
            "bot-message"
        );
        return;
    }

    await readStreamingResponse(response);
    return;
}

const data = await response.json();


            chatBody.innerHTML = "";

            (data.history || []).forEach(function (chat) {
                addMessage(chat.user_message, "user-message");
                addMessage(chat.bot_reply, "bot-message");
            });

            console.log(
                "Chat history loaded:",
                (data.history || []).length
            );

        } catch (error) {
            console.error("Chat history loading error:", error);
        }
    }

    // Show conversation list

async function showChatHistory() {

    historyPanel.style.display = "block";
    historyList.textContent = "Loading conversations...";

    try {
        const response = await fetch("/api/chatbot/history/", {
            method: "GET",
            credentials: "same-origin"
        });

        if (!response.ok) {
            historyList.textContent = "Unable to load chat history.";
            return;
        }

        const data = await response.json();
        historyList.innerHTML = "";

        if (!data.conversations || data.conversations.length === 0) {
            historyList.textContent = "No previous conversations.";
            return;
        }

        data.conversations.forEach(function (conversation) {

            const item = document.createElement("button");
            item.type = "button";
            item.className = "bvm-history-item";

            const icon = document.createElement("span");
            icon.className = "bvm-history-icon";
            icon.textContent = "▤";

            const details = document.createElement("div");
            details.className = "bvm-history-details";

            const title = document.createElement("span");
            title.className = "bvm-history-item-title";
            title.textContent = conversation.title || "New Chat";

            const date = document.createElement("span");
            date.className = "bvm-history-date";

            if (conversation.created_at) {
                const createdDate = new Date(conversation.created_at);

                date.textContent = isNaN(createdDate.getTime())
                    ? ""
                    : createdDate.toLocaleString([], {
                        month: "short",
                        day: "numeric",
                        year: "numeric",
                        hour: "2-digit",
                        minute: "2-digit"
                    });
            }

            const arrow = document.createElement("span");
            arrow.className = "bvm-history-arrow";
            arrow.textContent = "›";

            details.appendChild(title);
            details.appendChild(date);

            item.appendChild(icon);
            item.appendChild(details);
            item.appendChild(arrow);

            item.addEventListener("click", function () {
                openHistoryConversation(conversation.id);
            });

            historyList.appendChild(item);
        });

    } catch (error) {
        console.error("History panel error:", error);
        historyList.textContent = "Unable to load chat history.";
    }
}

    // Open selected conversation inside history panel
    // Open selected conversation inside main chatbot
async function openHistoryConversation(conversationId) {

    historyList.textContent = "Loading conversation...";

    try {
        const response = await fetch(
            "/api/chatbot/history/?conversation_id=" +
            encodeURIComponent(conversationId),
            {
                method: "GET",
                credentials: "same-origin"
            }
        );

        if (!response.ok) {
            historyList.textContent = "Unable to load this conversation.";
            return;
        }

        const data = await response.json();

        // Close history popup
        historyPanel.style.display = "none";

        // Set selected conversation as active
        currentConversationId = conversationId;

        // Clear existing chat messages
        chatBody.innerHTML = "";

        if (!data.history || data.history.length === 0) {
            addMessage(
                "No messages in this conversation.",
                "bot-message"
            );
            return;
        }

        // Display conversation inside main chatbot
        data.history.forEach(function (chat) {

            addMessage(
                chat.user_message,
                "user-message"
            );

            addMessage(
                chat.bot_reply,
                "bot-message"
            );

        });

        // Scroll to latest message
        chatBody.scrollTop = chatBody.scrollHeight;

    } catch (error) {

        console.error("Conversation loading error:", error);

        historyList.textContent =
            "Unable to load this conversation.";
    }
}

    // New Chat button
if (newChatBtn) {
    newChatBtn.addEventListener("click", function () {

        currentConversationId = null;

        chatbot.classList.add("active");
        chatToggle.style.setProperty("display", "none", "important");

        selectedDomain = "ems";
        window.currentChatService = null;

        // Clear input
        userInput.value = "";

        // Close history panel
        if (historyPanel) {
            historyPanel.style.display = "none";
        }

        // Restore welcome screen and service buttons
        chatBody.innerHTML = initialChatBodyHTML;

        // Scroll to top
        chatBody.scrollTop = 0;

        // Focus message input
        userInput.focus();

        console.log("New Chat Started");
    });
}
    // History button events
    if (historyBtn && historyPanel && historyClose && historyList) {

        historyBtn.addEventListener("click", showChatHistory);

        historyClose.addEventListener("click", function () {
            historyPanel.style.display = "none";
        });
    }

    // Service selection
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


// Service selection event (event delegation)
chatBody.addEventListener("click", function (event) {

    const button = event.target.closest("[data-service]");

    if (!button) return;

    const service = button.dataset.service;

    if (!serviceDomains[service]) {
        console.error("Unknown service:", service);
        return;
    }

    selectedDomain = serviceDomains[service];

    console.log("Selected Service:", service);
    console.log("Selected Domain:", selectedDomain);

    const welcomeMessage = serviceMessages[service];

    if (window.currentChatService !== service) {

        window.currentChatService = service;

        addMessage(service, "user-message");
        addMessage(welcomeMessage, "bot-message");
    }
});


async function readStreamingResponse(response) {

    const reader = response.body.getReader();
    const decoder = new TextDecoder();

    let buffer = "";
    let fullReply = "";
    let conversationId = null;

    // Temporary message element for live tokens
    const streamingMessage = document.createElement("div");
    streamingMessage.className = "message bot-message";

    chatBody.appendChild(streamingMessage);

    function scrollToBottom() {
        chatBody.scrollTop = chatBody.scrollHeight;
    }

    function processEvent(event) {

        if (event.type === "meta") {

            conversationId = event.conversation_id;

            if (conversationId) {
                currentConversationId = conversationId;
            }

        } else if (event.type === "token") {

            fullReply += event.content;
            streamingMessage.textContent = fullReply;

            scrollToBottom();

        } else if (event.type === "error") {

            console.error("Streaming error:", event.message);

        }
    }

    while (true) {

        const { value, done } = await reader.read();

        if (done) break;

        buffer += decoder.decode(value, { stream: true });

        const lines = buffer.split("\n");

        buffer = lines.pop();

        for (const line of lines) {

            if (!line.trim()) continue;

            const event = JSON.parse(line);

            processEvent(event);
        }
    }

    buffer += decoder.decode();

    if (buffer.trim()) {
        processEvent(JSON.parse(buffer));
    }

    // Replace temporary text with normal formatted message
    streamingMessage.remove();

    addMessage(
        fullReply || "No response received.",
        "bot-message"
    );
}


    // Send message to Django Backend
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

                credentials: "same-origin",

                body: JSON.stringify({
                    message: message,
                    domain: selectedDomain,
                    conversation_id: currentConversationId
                })
            });

            // Handle streaming and normal JSON responses
const contentType = response.headers.get("content-type") || "";

if (contentType.includes("application/x-ndjson")) {

    if (!response.ok) {
        addMessage("Unable to process the streaming response.", "bot-message");
        return;
    }

    await readStreamingResponse(response);
    return;
}

const data = await response.json();

            console.log("API RESPONSE DATA:", data);
            console.log("API REPLY:", data.reply);

            if (!response.ok) {

                addMessage(
                    data.reply || data.error || "Something went wrong.",
                    "bot-message"
                );

                return;
            }

            // Save conversation ID returned by backend
            if (data.conversation_id) {

                currentConversationId = data.conversation_id;

                console.log(
                    "CURRENT CONVERSATION ID:",
                    currentConversationId
                );
            }

            addMessage(
    data.reply || "No response received.",
    "bot-message",
    data.export_data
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
