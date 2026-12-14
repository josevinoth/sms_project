console.log("MY BVM SCRIPT CHECK 123");
console.log("BVM UPDATED SCRIPT LOADED - VERSION 2");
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

    // Hide launcher
    chatToggle.style.setProperty("display", "none", "important");
});

    // Close chatbot
closeChat.addEventListener("click", function () {
    chatbot.classList.remove("active");
    chatToggle.classList.remove("is-hidden");

    // Show launcher again
    chatToggle.style.removeProperty("display");
});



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
