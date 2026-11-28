// app.js —— 全局状态与服务地址配置
const config = require('./config.js')

const DEV_BASE = 'http://127.0.0.1:5001'              // 开发者工具模拟器
const LAN_BASE = (config && config.LAN_BASE) || DEV_BASE // 手机真机：电脑局域网 IP，见 config.js

App({
  globalData: {
    baseUrl: DEV_BASE,
    model: null,
    llm: null,
    herbs: [],
    herbsLoaded: false
  },

  onLaunch() {
    let base = LAN_BASE
    try {
      const info = wx.getSystemInfoSync()
      // 模拟器和电脑在同一台机器上，走回环地址最稳
      base = info.platform === 'devtools' ? DEV_BASE : LAN_BASE
    } catch (e) {
      base = LAN_BASE
    }
    // 手动改过的地址优先级最高（识别页「未连接」→ 改地址）
    const saved = wx.getStorageSync('mp_base_url')
    if (saved) base = saved
    this.globalData.baseUrl = base
    this.checkService()
  },

  // 探测后端是否在线，顺带缓存模型状态
  checkService() {
    return new Promise((resolve) => {
      wx.request({
        url: this.globalData.baseUrl + '/api/mp/config',
        timeout: 6000,
        success: (res) => {
          if (res.data && res.data.ok) {
            this.globalData.model = res.data.model
            this.globalData.llm = res.data.llm
            resolve(res.data)
          } else {
            resolve(null)
          }
        },
        fail: () => resolve(null)
      })
    })
  },

  setBaseUrl(url) {
    const clean = (url || '').trim().replace(/\/+$/, '')
    if (!clean) return
    this.globalData.baseUrl = clean
    wx.setStorageSync('mp_base_url', clean)
    this.globalData.herbsLoaded = false
    this.checkService()
  },

  // 恢复 config.js 里的默认地址（清掉手机上缓存的手动地址，换网络后常用）
  resetBaseUrl() {
    wx.removeStorageSync('mp_base_url')
    let base = LAN_BASE
    try {
      base = wx.getSystemInfoSync().platform === 'devtools' ? DEV_BASE : LAN_BASE
    } catch (e) {
      base = LAN_BASE
    }
    this.globalData.baseUrl = base
    this.globalData.herbsLoaded = false
    this.checkService()
    return base
  }
})
