// pages/history/history.js —— 识别记录
const api = require('../../utils/api.js')

Page({
  data: {
    records: [],
    loading: true,
    errMsg: ''
  },

  onShow() {
    this.load()
  },

  onPullDownRefresh() {
    this.load().then(() => wx.stopPullDownRefresh())
  },

  load() {
    this.setData({ loading: true, errMsg: '' })
    return api.request('/api/mp/history')
      .then((body) => {
        const records = (body.records || []).map((item) => {
          const top = item.top || {}
          return {
            id: item.id,
            ts: item.ts,
            filename: item.filename,
            pinyin: top.en || '',
            zh: top.zh || '',
            pct: top.prob != null ? (top.prob * 100).toFixed(1) : '-',
            thumb: api.absUrl(item.thumb_url || ''),
            elapsed: item.elapsed_ms
          }
        })
        this.setData({ records, loading: false })
      })
      .catch((err) => {
        this.setData({ loading: false, errMsg: err.message })
      })
  },

  previewThumb(e) {
    const url = e.currentTarget.dataset.url
    if (!url) return
    wx.previewImage({ urls: [url] })
  },

  goDetail(e) {
    const item = e.currentTarget.dataset.item
    if (!item || !item.pinyin) return
    wx.navigateTo({
      url: '/pages/detail/detail?pinyin=' + encodeURIComponent(item.pinyin) +
        '&zh=' + encodeURIComponent(item.zh) +
        '&prob=' + encodeURIComponent(item.pct)
    })
  },

  clearAll() {
    if (!this.data.records.length) return
    wx.showModal({
      title: '清空识别记录',
      content: '将删除全部 ' + this.data.records.length + ' 条记录及其缩略图，且无法恢复。',
      confirmText: '清空',
      confirmColor: '#b4472f',
      success: (res) => {
        if (!res.confirm) return
        api.request('/api/mp/history/clear', { method: 'POST' })
          .then((body) => {
            wx.showToast({ title: '已清空 ' + body.cleared + ' 条', icon: 'success' })
            this.setData({ records: [] })
          })
          .catch((err) => wx.showToast({ title: err.message, icon: 'none' }))
      }
    })
  }
})
