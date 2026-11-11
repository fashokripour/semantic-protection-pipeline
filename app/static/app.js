let chatId = null;
const messages = document.getElementById("messages");
const promptBox = document.getElementById("prompt");
const sendButton = document.getElementById("sendButton");
const runInfo = document.getElementById("runInfo");

function addMessage(role, content) {
  const el = document.createElement("div");
  el.className = `message ${role}`;
  el.textContent = content;
  messages.appendChild(el);
  messages.scrollTop = messages.scrollHeight;
}
function systemMessage(content) {
  const el = document.createElement("div");
  el.className = "system";
  el.textContent = content;
  messages.appendChild(el);
}

document.getElementById("createChat").addEventListener("click", async () => {
  const user_id = document.getElementById("userId").value.trim();
  const title = document.getElementById("chatTitle").value.trim() || "New chat";
  if (!user_id) return alert("شناسه کاربر را وارد کنید.");
  const response = await fetch("/api/v1/chats", {
    method: "POST", headers: {"Content-Type": "application/json"},
    body: JSON.stringify({user_id, title})
  });
  if (!response.ok) return alert("ایجاد گفتگو ناموفق بود.");
  const data = await response.json();
  chatId = data.id;
  messages.innerHTML = "";
  systemMessage(`گفتگو ایجاد شد: ${chatId}`);
  promptBox.disabled = false;
  sendButton.disabled = false;
  runInfo.textContent = "گفتگو آماده است.";
});

document.getElementById("messageForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const content = promptBox.value.trim();
  if (!chatId || !content) return;
  addMessage("user", content);
  promptBox.value = "";
  promptBox.disabled = true;
  sendButton.disabled = true;
  runInfo.textContent = "در حال اجرای Pipeline...";
  try {
    const response = await fetch(`/api/v1/chats/${chatId}/messages`, {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({content})
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "Pipeline failed");
    if (data.answer) addMessage("assistant", data.answer);
    else systemMessage(data.message || "درخواست تکمیل نشد.");
    runInfo.textContent = `Run: ${data.run_id} | Status: ${data.status}` +
      (data.judge_score !== undefined ? ` | Judge score: ${data.judge_score}` : "");
  } catch (error) {
    systemMessage(`خطا: ${error.message}`);
    runInfo.textContent = "اجرای Pipeline با خطا مواجه شد.";
  } finally {
    promptBox.disabled = false;
    sendButton.disabled = false;
    promptBox.focus();
  }
});
