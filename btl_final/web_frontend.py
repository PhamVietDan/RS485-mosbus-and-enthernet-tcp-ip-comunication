from flask import Flask, request, jsonify, render_template_string
from datetime import datetime
import threading

app = Flask(__name__)

# Store latest payload for dashboard
latest_data = {
    'updated_at': None,
    'sensors': {}
}

DASHBOARD_HTML = '''
<!doctype html>
<html lang="vi">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>🌿 Hệ Thống Giám Sát Cảm Biến IoT</title>
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap" rel="stylesheet">
  <style>
    * {margin:0; padding:0; box-sizing:border-box}
    
    body {
      font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
      background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
      min-height: 100vh;
      padding: 30px 20px;
      position: relative;
      overflow-x: hidden;
    }
    
    body::before {
      content: '';
      position: fixed;
      top: 0;
      left: 0;
      width: 100%;
      height: 100%;
      background: 
        radial-gradient(circle at 20% 50%, rgba(255,255,255,0.1) 0%, transparent 50%),
        radial-gradient(circle at 80% 80%, rgba(255,255,255,0.08) 0%, transparent 50%);
      pointer-events: none;
      z-index: 0;
    }
    
    .container {
      max-width: 1800px;
      margin: 0 auto;
      position: relative;
      z-index: 1;
    }
    
    .header {
      background: rgba(255, 255, 255, 0.95);
      backdrop-filter: blur(20px);
      padding: 25px 40px;
      border-radius: 20px;
      box-shadow: 0 20px 60px rgba(0,0,0,0.3);
      margin-bottom: 30px;
      display: flex;
      justify-content: space-between;
      align-items: center;
      border: 1px solid rgba(255,255,255,0.3);
    }
    
    h1 {
      background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
      -webkit-background-clip: text;
      -webkit-text-fill-color: transparent;
      background-clip: text;
      font-size: 32px;
      display: flex;
      align-items: center;
      gap: 15px;
      font-weight: 800;
      letter-spacing: -0.5px;
    }
    
    .icon {
      font-size: 36px;
      filter: drop-shadow(0 2px 4px rgba(0,0,0,0.1));
    }
    
    .updated {
      background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
      color: white;
      font-size: 14px;
      padding: 12px 20px;
      border-radius: 25px;
      display: flex;
      align-items: center;
      gap: 10px;
      font-weight: 600;
      box-shadow: 0 4px 15px rgba(102, 126, 234, 0.4);
    }
    
    .status-indicator {
      width: 12px;
      height: 12px;
      border-radius: 50%;
      background: #2ecc71;
      box-shadow: 0 0 0 3px rgba(46, 204, 113, 0.3);
      animation: pulse 2s cubic-bezier(0.4, 0, 0.6, 1) infinite;
    }
    
    @keyframes pulse {
      0%, 100% { 
        transform: scale(1);
        box-shadow: 0 0 0 3px rgba(46, 204, 113, 0.3);
      }
      50% { 
        transform: scale(1.1);
        box-shadow: 0 0 0 6px rgba(46, 204, 113, 0.1);
      }
    }
    
    .sensors-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(500px, 1fr));
      gap: 30px;
      margin-bottom: 30px;
    }
    
    .sensor-card {
      background: rgba(255, 255, 255, 0.95);
      backdrop-filter: blur(20px);
      border-radius: 20px;
      padding: 35px;
      box-shadow: 0 20px 60px rgba(0,0,0,0.3);
      border: 1px solid rgba(255,255,255,0.3);
      transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
      position: relative;
      overflow: hidden;
    }
    
    .sensor-card::before {
      content: '';
      position: absolute;
      top: 0;
      left: 0;
      right: 0;
      height: 6px;
      background: linear-gradient(90deg, var(--sensor-color-1), var(--sensor-color-2));
    }
    
    .sensor-card:hover {
      transform: translateY(-5px);
      box-shadow: 0 25px 70px rgba(0,0,0,0.4);
    }
    
    .data-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
      gap: 20px;
      margin-top: 25px;
    }
    
    .data-item {
      background: linear-gradient(135deg, #f8f9fa 0%, #e9ecef 100%);
      padding: 25px 20px;
      border-radius: 16px;
      text-align: center;
      border: 2px solid #e9ecef;
      transition: all 0.3s ease;
    }
    
    .data-item:hover {
      transform: translateY(-3px);
      box-shadow: 0 8px 20px rgba(0,0,0,0.12);
      border-color: var(--sensor-color-1);
    }
    
    .data-label {
      font-size: 13px;
      font-weight: 700;
      color: #6b7280;
      text-transform: uppercase;
      letter-spacing: 1px;
      margin-bottom: 12px;
    }
    
    .data-value {
      font-size: 48px;
      font-weight: 800;
      background: linear-gradient(135deg, var(--sensor-color-1), var(--sensor-color-2));
      -webkit-background-clip: text;
      -webkit-text-fill-color: transparent;
      background-clip: text;
      line-height: 1;
      font-family: 'Inter', sans-serif;
      letter-spacing: -2px;
    }
    
    .data-unit {
      font-size: 18px;
      font-weight: 600;
      color: #9ca3af;
      margin-top: 8px;
    }
    
    .sensor-1 {
      --sensor-color-1: #f093fb;
      --sensor-color-2: #f5576c;
    }
    
    .sensor-2 {
      --sensor-color-1: #4facfe;
      --sensor-color-2: #00f2fe;
    }
    
    .sensor-3 {
      --sensor-color-1: #43e97b;
      --sensor-color-2: #38f9d7;
    }
    
    .sensor-header {
      text-align: center;
      margin-bottom: 30px;
      padding-bottom: 20px;
      border-bottom: 2px solid #f0f0f0;
    }
    
    .sensor-title {
      font-size: 28px;
      font-weight: 800;
      background: linear-gradient(135deg, var(--sensor-color-1), var(--sensor-color-2));
      -webkit-background-clip: text;
      -webkit-text-fill-color: transparent;
      background-clip: text;
      margin-bottom: 8px;
      letter-spacing: -0.5px;
    }
    
    .sensor-subtitle {
      font-size: 14px;
      color: #9ca3af;
      font-weight: 500;
      text-transform: uppercase;
      letter-spacing: 1px;
    }
    

    
    .no-data {
      text-align: center;
      padding: 80px 40px;
      background: rgba(255, 255, 255, 0.95);
      backdrop-filter: blur(20px);
      border-radius: 20px;
      color: #6b7280;
      font-size: 20px;
      box-shadow: 0 20px 60px rgba(0,0,0,0.3);
      border: 1px solid rgba(255,255,255,0.3);
      font-weight: 600;
    }
    
    .no-data::before {
      content: '⏳';
      display: block;
      font-size: 64px;
      margin-bottom: 20px;
      animation: rotate 2s linear infinite;
    }
    
    @keyframes rotate {
      from { transform: rotate(0deg); }
      to { transform: rotate(360deg); }
    }
    
    /* Color schemes for gauge arcs */
    .sensor-1 .gauge-arc {
      border-top-color: #f093fb;
      border-right-color: #f5576c;
    }
    
    .sensor-2 .gauge-arc {
      border-top-color: #4facfe;
      border-right-color: #00f2fe;
    }
    
    .sensor-3 .gauge-arc {
      border-top-color: #43e97b;
      border-right-color: #38f9d7;
    }
    
    @media (max-width: 768px) {
      .sensors-grid {
        grid-template-columns: 1fr;
      }
      .gauges-container {
        grid-template-columns: 1fr;
      }
      h1 {
        font-size: 24px;
      }
    }
  </style>
</head>
<body>
  <div class="container">
    <div class="header">
      <h1><span class="icon">🌡️</span> Sensor Monitoring Dashboard</h1>
      <div class="updated" id="updated">
        <span class="status-indicator"></span>
        <span id="time">Waiting...</span>
      </div>
    </div>
    <div id="content" class="sensors-grid">
      <div class="no-data">⏳ Đang chờ dữ liệu từ sensors...</div>
    </div>
  </div>

<script>
function formatValue(value) {
  if (value === null || value === undefined || value === '---') {
    return '--';
  }
  return typeof value === 'number' ? value.toFixed(1) : value;
}

async function fetchLatest(){
  try{
    const r = await fetch('/latest');
    const j = await r.json();
    
    const updateTime = j.updated_at ? new Date(j.updated_at).toLocaleString('vi-VN') : 'Chưa có dữ liệu';
    document.getElementById('time').innerText = updateTime;
    
    const sensors = j.sensors || {};
    const sensorIds = Object.keys(sensors).sort((a,b) => parseInt(a) - parseInt(b));
    
    if (!sensorIds.length) {
      document.getElementById('content').innerHTML = '<div class="no-data">⏳ Đang chờ dữ liệu từ sensors...</div>';
      return;
    }
    
    let html = '';
    for (const id of sensorIds) {
      const s = sensors[id];
      const sensorNum = parseInt(id) || id;
      
      html += `<div class="sensor-card sensor-${sensorNum}">`;
      html += `<div class="sensor-header">`;
      html += `<div class="sensor-title">Sensor ${sensorNum}</div>`;
      html += `<div class="sensor-subtitle">Real-time Monitoring</div>`;
      html += `</div>`;
      
      html += `<div class="data-grid">`;
      
      // Display all available data
      if (s.humidity !== undefined && s.humidity !== null) {
        html += `
          <div class="data-item">
            <div class="data-label">Humidity</div>
            <div class="data-value">${formatValue(s.humidity)}</div>
            <div class="data-unit">%</div>
          </div>
        `;
      }
      
      if (s.temperature !== undefined && s.temperature !== null) {
        html += `
          <div class="data-item">
            <div class="data-label">Temperature</div>
            <div class="data-value">${formatValue(s.temperature)}</div>
            <div class="data-unit">°C</div>
          </div>
        `;
      }
      
      if (s.moisture !== undefined && s.moisture !== null) {
        html += `
          <div class="data-item">
            <div class="data-label">Moisture</div>
            <div class="data-value">${formatValue(s.moisture)}</div>
            <div class="data-unit">%</div>
          </div>
        `;
      }
      
      if (s.conductivity !== undefined && s.conductivity !== null) {
        html += `
          <div class="data-item">
            <div class="data-label">Conductivity</div>
            <div class="data-value">${formatValue(s.conductivity)}</div>
            <div class="data-unit">µS/cm</div>
          </div>
        `;
      }
      
      if (s.ph !== undefined && s.ph !== null) {
        html += `
          <div class="data-item">
            <div class="data-label">pH</div>
            <div class="data-value">${formatValue(s.ph)}</div>
            <div class="data-unit"></div>
          </div>
        `;
      }
      
      if (s.nitrogen !== undefined && s.nitrogen !== null) {
        html += `
          <div class="data-item">
            <div class="data-label">Nitrogen (N)</div>
            <div class="data-value">${formatValue(s.nitrogen)}</div>
            <div class="data-unit">mg/kg</div>
          </div>
        `;
      }
      
      if (s.phosphate !== undefined && s.phosphate !== null) {
        html += `
          <div class="data-item">
            <div class="data-label">Phosphate (P)</div>
            <div class="data-value">${formatValue(s.phosphate)}</div>
            <div class="data-unit">mg/kg</div>
          </div>
        `;
      }
      
      if (s.potassium !== undefined && s.potassium !== null) {
        html += `
          <div class="data-item">
            <div class="data-label">Potassium (K)</div>
            <div class="data-value">${formatValue(s.potassium)}</div>
            <div class="data-unit">mg/kg</div>
          </div>
        `;
      }
      
      if (s.salinity !== undefined && s.salinity !== null) {
        html += `
          <div class="data-item">
            <div class="data-label">Salinity</div>
            <div class="data-value">${formatValue(s.salinity)}</div>
            <div class="data-unit"></div>
          </div>
        `;
      }
      
      if (s.tds !== undefined && s.tds !== null) {
        html += `
          <div class="data-item">
            <div class="data-label">TDS</div>
            <div class="data-value">${formatValue(s.tds)}</div>
            <div class="data-unit"></div>
          </div>
        `;
      }
      
      html += `</div>`;
      html += `</div>`;
    }
    
    document.getElementById('content').innerHTML = html;
  } catch(e) {
    document.getElementById('content').innerHTML = 
      `<div class="no-data">❌ Lỗi tải dữ liệu: ${e.message}</div>`;
  }
}

setInterval(fetchLatest, 1500);
fetchLatest();
</script>
</body>
</html>
'''

@app.route('/ingest', methods=['POST'])
def ingest():
    try:
        payload = request.get_json(force=True)
        if not payload:
            return jsonify({'error':'empty payload'}), 400

        sensor_id = payload.get('sensor_id')
        if sensor_id is None:
            # allow payloads without explicit sensor_id; store under 'unknown'
            sensor_id = 'unknown'

        latest_data['sensors'][str(sensor_id)] = payload
        latest_data['updated_at'] = datetime.now().isoformat()

        # Return OK
        return jsonify({'status':'OK', 'received_at': latest_data['updated_at']}), 200

    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/latest')
def latest():
    return jsonify(latest_data)

@app.route('/')
def index():
    return render_template_string(DASHBOARD_HTML)

if __name__ == '__main__':
    # Run with threaded=True to accept frequent POSTs from server
    app.run(host='127.0.0.1', port=5000, threaded=True)
