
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
    function addMessage(message, type) {

        const div = document.createElement("div");

        console.log("BVM addMessage CALLED:", message);

        div.className = "message " + type;

        const urlRegex = /(Excel|PDF) URL:\s*(https?:\/\/[^\s]+|\/[^\s]+)|URL:\s*(https?:\/\/[^\s]+|\/[^\s]+)/gi;

        let lastIndex = 0;
        let match;

        while ((match = urlRegex.exec(message)) !== null) {

            div.appendChild(
                document.createTextNode(
                    message.substring(lastIndex, match.index)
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
            document.createTextNode(
                message.substring(lastIndex)
            )
        );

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
