"use strict";

const demoConfirmButton = document.querySelector("#demo-confirm");
const connectionStatus = document.querySelector("#connection-status");
const connectionMessage = document.querySelector("#connection-message");

demoConfirmButton.addEventListener("click", () => {
  connectionStatus.textContent = "Проверка невозможна";
  connectionMessage.textContent =
    "Демо-сессия не проверена: официальный коннектор не настроен. Котировки, инструменты и сигналы недоступны.";
});
