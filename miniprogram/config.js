// config.js —— 真机调试唯一需要改的地方：跑 Flask 的那台电脑的局域网地址
//
// 本文件由 scripts/update_lan_ip.py 自动生成，也可以手动改。
// 换 Wi-Fi / 换网线 / 重启路由后 IP 会变，重新执行：
//     py scripts/update_lan_ip.py
// 模拟器不受影响，仍用 127.0.0.1。
//
// 注意：手机和电脑必须能互相访问（同一 Wi-Fi，或电脑连手机热点）。
module.exports = {
  LAN_BASE: 'http://10.70.64.27:5001'
}
