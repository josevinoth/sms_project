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
    let selectedDomain = "customer";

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

    // Add messages
    function addMessage(message, type) {

        const div = document.createElement("div");

        div.className = "message " + type;
        div.textContent = message;

        chatBody.appendChild(div);
        chatBody.scrollTop = chatBody.scrollHeight;
    }

    // Service selection
    document.querySelectorAll("[data-service]").forEach(function (button) {

        button.addEventListener("click", function () {

            const service = button.dataset.service;

            // Select domain
            if (button.dataset.domain) {
                selectedDomain = button.dataset.domain;
            } else if (service === "Employee Services") {
                selectedDomain = "fms";
            } else {
                selectedDomain = "customer";
            }

            addMessage(service, "user-message");

            if (service === "Employee Services") {

                addMessage(
                    "Welcome to Employee Services! You can ask about FMS, PMS, SMS, TMS, WMS and Fleet Management.",
                    "bot-message"
                );

            } else {

                addMessage(
                    "Welcome to Customer Services! You can ask about shipment tracking, booking enquiries and delivery information.",
                    "bot-message"
                );

            }

        });

    });

    // Send message to Django Backend
    async function sendMessage() {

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
    sendButton.addEventListener("click", sendMessage);

    // Enter key
    userInput.addEventListener("keydown", function (event) {

        if (event.key === "Enter") {
            event.preventDefault();
            sendMessage();
        }

    });

});