const { contextBridge, ipcRenderer } = require('electron')


contextBridge.exposeInMainWorld('activationAPI', {
  getState: () => ipcRenderer.invoke('license:get-state'),
  copyMachineCode: () => ipcRenderer.invoke('license:copy-machine-code'),
  activate: (activationCode) => ipcRenderer.invoke('license:activate', activationCode),
  quit: () => ipcRenderer.invoke('license:quit')
})
