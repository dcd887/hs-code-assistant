// app.js
App({
  globalData: {
    // ===== 部署模式开关 =====
    // false = 本地调试（走 localApiBase，开发者工具用）
    // true  = 微信云托管（走 wx.cloud.callContainer，上线用，免域名备案）
    useCloud: true,
    // 云托管环境ID：开通云开发/云托管后，在「云开发控制台 → 设置」复制替换
    cloudEnv: 'prodcloud1-d2gk927s8-d7a04fbbe44',
    // 云托管服务名（在云托管创建的服务名，需与控制台一致）
    cloudService: 'hs-code-api',
    // 本地调试地址（useCloud=false 时生效）
    localApiBase: 'http://127.0.0.1:8000',
    history: []
  },

  onLaunch() {
    // 云托管初始化（useCloud=true 时）
    if (wx.cloud && this.globalData.useCloud) {
      wx.cloud.init({
        env: this.globalData.cloudEnv,
        traceUser: false
      })
    }
    // 加载历史记录
    const history = wx.getStorageSync('searchHistory') || []
    this.globalData.history = history
  },

  addHistory(item) {
    this.globalData.history.unshift({
      ...item,
      time: new Date().toLocaleString()
    })
    if (this.globalData.history.length > 50) {
      this.globalData.history = this.globalData.history.slice(0, 50)
    }
    wx.setStorageSync('searchHistory', this.globalData.history)
  },

  /**
   * 统一请求封装：自动在「本地 wx.request」和「云托管 callContainer」间切换
   * @param {Object} opts { path, method, data, success, fail, complete }
   */
  request(opts) {
    const g = this.globalData
    if (g.useCloud && wx.cloud) {
      wx.cloud.callContainer({
        config: { env: g.cloudEnv },
        path: opts.path,
        method: opts.method || 'GET',
        data: opts.data || {},
        // X-WX-SERVICE 必填，指定云托管服务名
        header: Object.assign(
          { 'X-WX-SERVICE': g.cloudService, 'content-type': 'application/json' },
          opts.header || {}
        ),
        timeout: 30000,
        success: (res) => {
          // callContainer 的业务数据在 res.data
          opts.success && opts.success({ statusCode: res.statusCode, data: res.data })
        },
        fail: opts.fail,
        complete: opts.complete
      })
    } else {
      wx.request({
        url: `${g.localApiBase}${opts.path}`,
        method: opts.method || 'GET',
        data: opts.data || {},
        header: { 'content-type': 'application/json' },
        timeout: 30000,
        success: opts.success,
        fail: opts.fail,
        complete: opts.complete
      })
    }
  }
})
