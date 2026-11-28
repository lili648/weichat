// utils/api.js —— 统一封装小程序对 Flask 服务的调用
const DEFAULT_BASE = 'http://127.0.0.1:5001'

function baseUrl() {
  const app = getApp()
  if (app && app.globalData && app.globalData.baseUrl) {
    return app.globalData.baseUrl
  }
  return wx.getStorageSync('mp_base_url') || DEFAULT_BASE
}

// 后端返回的是相对路径，这里拼成可直接给 <image src> 用的绝对地址
function absUrl(path) {
  if (!path) return ''
  if (/^https?:\/\//i.test(path)) return path
  return baseUrl() + (path.charAt(0) === '/' ? path : '/' + path)
}

function request(path, options) {
  const opts = options || {}
  const url = baseUrl() + path
  return new Promise((resolve, reject) => {
    wx.request({
      url: url,
      method: opts.method || 'GET',
      data: opts.data || {},
      header: { 'content-type': 'application/json' },
      timeout: opts.timeout || 30000,
      success(res) {
        const body = res.data
        if (res.statusCode === 200 && body && body.ok) {
          resolve(body)
        } else {
          reject(new Error((body && body.error) || ('请求失败 ' + res.statusCode)))
        }
      },
      fail(err) {
        reject(new Error('连不上 ' + url + '（' + (err.errMsg || '网络异常') + '）'))
      }
    })
  })
}

// 上传图片识别：multipart 字段名固定为 image，与后端保持一致
function uploadImage(filePath, options) {
  const opts = options || {}
  const save = opts.save === false ? '?save=0' : ''
  const url = baseUrl() + '/api/mp/recognize' + save
  return new Promise((resolve, reject) => {
    wx.uploadFile({
      url: url,
      filePath: filePath,
      name: 'image',
      timeout: 60000,
      success(res) {
        let body = res.data
        if (typeof body === 'string') {
          try {
            body = JSON.parse(body)
          } catch (e) {
            reject(new Error('服务返回内容异常'))
            return
          }
        }
        if (res.statusCode === 200 && body && body.ok) {
          resolve(body)
        } else {
          reject(new Error((body && body.error) || ('识别失败 ' + res.statusCode)))
        }
      },
      fail(err) {
        reject(new Error('上传失败，连不上 ' + url + '（' + (err.errMsg || '网络异常') + '）'))
      }
    })
  })
}

// 图鉴数据缓存到全局，避免每次进页面都请求
function loadHerbs(force) {
  const app = getApp()
  if (!force && app.globalData.herbsLoaded && app.globalData.herbs.length) {
    return Promise.resolve(app.globalData.herbs)
  }
  return request('/api/mp/herbs').then((body) => {
    const list = (body.herbs || []).map((item) => {
      item.image_url = absUrl(item.image)
      return item
    })
    app.globalData.herbs = list
    app.globalData.herbsLoaded = true
    return list
  })
}

module.exports = {
  baseUrl,
  absUrl,
  request,
  uploadImage,
  loadHerbs
}
