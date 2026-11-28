// pages/index/index.js —— 拍照 / 相册识别
const api = require('../../utils/api.js')

Page({
  data: {
    imgPath: '',
    loading: false,
    result: null,
    topList: [],
    serviceOk: false,
    showSetting: false,
    baseInput: '',
    addrHint: '',
    errMsg: ''
  },

  onLoad() {
    this.syncService()
  },

  goChat() {
    wx.navigateTo({ url: '/pages/chat/chat' })
  },

  onShow() {
    this.syncService()
  },

  syncService() {
    const app = getApp()
    this.setData({ baseInput: api.baseUrl() })
    app.checkService().then((info) => {
      const model = (info && info.model) || null
      // 注意：模型是懒加载的，首屏 ready 一定是 false，不能拿它当「连没连上」的判据
      const reachable = !!info
      this.setData({ serviceOk: reachable })
      if (!this.hinted) {
        if (!reachable) {
          // 真机上连不上时直接把改地址的卡片弹出来，省得用户不知道点哪里
          this.hinted = true
          this.setData({
            showSetting: true,
            addrHint: '连不上 ' + api.baseUrl() + '。请填电脑的局域网地址（run_mp.py 启动时打印的那行），' +
              '并确认手机已「打开调试」、与电脑在同一网络。'
          })
        } else if (model && model.error) {
          this.hinted = true
          this.setData({ errMsg: '服务已连上，但模型加载失败：' + model.error })
        }
      }
    })
  },

  toggleSetting() {
    this.setData({ showSetting: !this.data.showSetting })
  },

  onBaseInput(e) {
    this.setData({ baseInput: e.detail.value })
  },

  saveBase() {
    const value = this.data.baseInput
    if (!value) return
    getApp().setBaseUrl(value)
    this.setData({ showSetting: false, errMsg: '', addrHint: '' })
    wx.showToast({ title: '地址已保存', icon: 'success' })
    this.hinted = false
    setTimeout(() => this.syncService(), 400)
  },

  // 清掉手机缓存的手动地址，回到 config.js 默认值
  resetBase() {
    const base = getApp().resetBaseUrl()
    this.setData({ baseInput: base, addrHint: '', errMsg: '' })
    wx.showToast({ title: '已恢复默认', icon: 'none' })
    this.hinted = false
    setTimeout(() => this.syncService(), 400)
  },

  // 拍照
  takePhoto() {
    this.pick(['camera'])
  },

  // 相册
  pickAlbum() {
    this.pick(['album'])
  },

  pick(sourceType) {
    if (this.data.loading) return
    wx.chooseMedia({
      count: 1,
      mediaType: ['image'],
      sourceType: sourceType,
      sizeType: ['compressed'],
      success: (res) => {
        const file = res.tempFiles && res.tempFiles[0]
        if (file && file.tempFilePath) {
          this.doRecognize(file.tempFilePath)
        }
      },
      fail: (err) => {
        if (err && err.errMsg && err.errMsg.indexOf('cancel') === -1) {
          wx.showToast({ title: '选择图片失败', icon: 'none' })
        }
      }
    })
  },

  doRecognize(path) {
    this.setData({ loading: true, imgPath: path, errMsg: '', result: null })
    wx.showLoading({ title: '识别中…', mask: true })
    api.uploadImage(path)
      .then((body) => {
        wx.hideLoading()
        const topk = (body.topk || []).map((item, index) => ({
          zh: item.zh,
          en: item.en,
          pct: (item.prob * 100).toFixed(1),
          ratio: Math.max(4, Math.round(item.prob * 100)),
          main: index === 0
        }))
        const profile = body.profile || {}
        this.setData({
          loading: false,
          result: {
            zh: body.top.zh,
            en: body.top.en,
            pct: (body.top.prob * 100).toFixed(1),
            elapsed: body.elapsed_ms,
            category: profile.category || '',
            nature: profile.nature || '',
            summary: profile.summary || '',
            alias: profile.alias || '',
            recordId: body.record ? body.record.id : ''
          },
          topList: topk
        })
        wx.vibrateShort({ type: 'light' })
      })
      .catch((err) => {
        wx.hideLoading()
        this.setData({ loading: false, errMsg: err.message || '识别失败' })
      })
  },

  previewImage() {
    if (!this.data.imgPath) return
    wx.previewImage({ urls: [this.data.imgPath] })
  },

  goDetail() {
    const r = this.data.result
    if (!r) return
    wx.navigateTo({
      url: '/pages/detail/detail?pinyin=' + encodeURIComponent(r.en || '') +
        '&zh=' + encodeURIComponent(r.zh || '') +
        '&prob=' + encodeURIComponent(r.pct || '')
    })
  },

  goCatalog() {
    wx.switchTab({ url: '/pages/catalog/catalog' })
  },

  reset() {
    this.setData({ imgPath: '', result: null, topList: [], errMsg: '' })
  }
})
