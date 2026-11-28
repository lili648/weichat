// pages/catalog/catalog.js —— 20 类饮片图鉴
const api = require('../../utils/api.js')

const PREVIEW = 2 // 一行 2 列，首屏只展示一行

Page({
  data: {
    herbs: [],
    filtered: [],
    shown: [],
    keyword: '',
    loading: true,
    errMsg: '',
    expanded: false,
    canExpand: false,
    moreText: ''
  },

  onShow() {
    this.load(true)
  },

  onPullDownRefresh() {
    this.load(true).then(() => wx.stopPullDownRefresh())
  },

  load(force) {
    this.setData({ loading: true, errMsg: '' })
    return api.loadHerbs(force)
      .then((list) => {
        this.setData({ herbs: list, loading: false })
        this.applyFilter(this.data.keyword, list)
      })
      .catch((err) => {
        this.setData({ loading: false, errMsg: err.message })
      })
  },

  onKeyword(e) {
    const keyword = e.detail.value
    this.setData({ keyword, expanded: false })
    this.applyFilter(keyword, this.data.herbs)
  },

  applyFilter(keyword, herbs) {
    const kw = (keyword || '').trim().toLowerCase()
    let filtered = herbs
    if (kw) {
      filtered = herbs.filter((item) => {
        const text = (item.zh + item.pinyin + (item.profile.category || '') + (item.profile.alias || '')).toLowerCase()
        return text.indexOf(kw) !== -1
      })
    }
    this.setData({ filtered })
    this.refresh(keyword, filtered, this.data.expanded)
  },

  refresh(keyword, filtered, expanded) {
    const searching = (keyword || '').trim() !== ''
    const canExpand = !searching && filtered.length > PREVIEW
    const shown = (searching || expanded) ? filtered : filtered.slice(0, PREVIEW)
    const rest = filtered.length - shown.length
    const moreText = expanded ? '收起' : '展开全部 ' + filtered.length + ' 味（还有 ' + rest + ' 味）'
    this.setData({ shown, canExpand, moreText })
  },

  toggleExpand() {
    if (!this.data.canExpand) return
    const expanded = !this.data.expanded
    this.setData({ expanded })
    this.refresh(this.data.keyword, this.data.filtered, expanded)
  },

  goDetail(e) {
    const item = e.currentTarget.dataset.item
    if (!item) return
    wx.navigateTo({
      url: '/pages/detail/detail?pinyin=' + encodeURIComponent(item.pinyin) +
        '&zh=' + encodeURIComponent(item.zh)
    })
  }
})
