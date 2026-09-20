const machineCode = document.querySelector("#machine-code");
const activationCode = document.querySelector("#activation-code");
const status = document.querySelector("#status");
const activateButton = document.querySelector("#activate");
const copyButton = document.querySelector("#copy-machine-code");
const quitButton = document.querySelector("#quit");


function showStatus(message, tone = "info") {
  status.textContent = message || "";
  status.dataset.tone = tone;
}


async function initialize() {
  const state = await window.activationAPI.getState();
  machineCode.textContent = state.machineCode;
  if (state.error) showStatus(state.error, "warning");
  activationCode.focus();
}


copyButton.addEventListener("click", async () => {
  await window.activationAPI.copyMachineCode();
  copyButton.textContent = "已复制";
  window.setTimeout(() => { copyButton.textContent = "复制机器码"; }, 1500);
});


activateButton.addEventListener("click", async () => {
  activateButton.disabled = true;
  showStatus("正在验证激活码…");
  const result = await window.activationAPI.activate(activationCode.value);
  if (!result.ok) {
    showStatus(result.error, "error");
    activateButton.disabled = false;
    activationCode.focus();
    return;
  }
  showStatus("激活成功，正在启动管理平台…", "success");
});


activationCode.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) activateButton.click();
});


quitButton.addEventListener("click", () => window.activationAPI.quit());


initialize().catch((error) => showStatus(`激活页面初始化失败：${error.message}`, "error"));
