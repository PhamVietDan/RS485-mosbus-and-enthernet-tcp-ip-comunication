import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox
import threading
import time
import struct
import serial
import socket
import json
from datetime import datetime

# Constants
TIMEOUT = 1.0
READ_INTERVAL = 1.0
REG_READ_START = 0x0000
REG_READ_COUNT = 2
UPDATE_CONFIG = "update_config"

# Mapping code→actual baudrate
BAUD_MAP = {1: 4800, 2: 9600}

class SharedSerialPort:
    """Quản lý cổng COM dùng chung cho 2 slave"""
    def __init__(self, com_port, baudrate):
        self.com_port = com_port
        self.baudrate = baudrate
        self.ser = None
        self.lock = threading.Lock()
        self.connected = False
        
    def connect(self):
        try:
            self.ser = serial.Serial(
                port=self.com_port,
                baudrate=self.baudrate,
                bytesize=8,
                parity=serial.PARITY_NONE,
                stopbits=1,
                timeout=TIMEOUT
            )
            self.connected = True
            return True
        except Exception as e:
            print(f"[SharedPort] Lỗi kết nối {self.com_port}: {e}")
            self.connected = False
            return False
    
    def disconnect(self):
        if self.ser:
            try:
                self.ser.close()
            except:
                pass
            self.connected = False
    
    def transceive(self, request_data, timeout_ms=100):
        """Gửi request và đọc response với timeout"""
        if not self.connected or not self.ser:
            return None
        
        with self.lock:
            try:
                self.ser.reset_input_buffer()
                self.ser.reset_output_buffer()
                
                self.ser.write(request_data)
                
                # Đọc response với timeout
                start_time = time.time()
                response = b''
                while time.time() - start_time < timeout_ms / 1000.0:
                    if self.ser.in_waiting > 0:
                        response += self.ser.read(self.ser.in_waiting)
                        if len(response) >= 7:  # Min response length
                            break
                    time.sleep(0.01)
                
                return response if response else None
            except Exception as e:
                print(f"[SharedPort] Lỗi truyền thông: {e}")
                return None

class SensorPanel(ttk.LabelFrame):
    def __init__(self, parent, sensor_id, shared_port, read_count=2, **kwargs):
        super().__init__(parent, text=f"Sensor {sensor_id}", padding=10, **kwargs)
        self.sensor_id = sensor_id
        self.shared_port = shared_port
        self.running = False
        self.current_slave_id = sensor_id
        self.current_baudrate = 4800
        # how many registers to read (2 for humidity/temp, 4 for soil, 9 for extended soil)
        self.read_count = read_count

        # pending (temporary) configuration values
        self.pending_slave_id = sensor_id
        self.pending_baudrate = 4800
        self.use_pending_config = False

        self.setup_gui()

    def setup_gui(self):
        # Configuration Frame
        config_frame = ttk.Frame(self)
        config_frame.pack(fill=tk.X, pady=5)

        ttk.Label(config_frame, text="Slave ID:").grid(row=0, column=0, padx=5)
        self.slave_id = ttk.Entry(config_frame, width=5)
        self.slave_id.insert(0, str(self.current_slave_id))
        self.slave_id.grid(row=0, column=1, padx=5)

        self.start_btn = ttk.Button(config_frame, text="Start", command=self.toggle_sensor)
        self.start_btn.grid(row=0, column=2, padx=5)

        self.status = ttk.Label(config_frame, text="Stopped", foreground="red")
        self.status.grid(row=0, column=3, padx=15)

        # Write Register Frame
        write_frame = ttk.Frame(self)
        write_frame.pack(fill=tk.X, pady=5)

        ttk.Label(write_frame, text="Register:").grid(row=0, column=0, padx=5)
        self.reg_addr = ttk.Entry(write_frame, width=10)
        self.reg_addr.insert(0, "0x07D0")
        self.reg_addr.grid(row=0, column=1, padx=5)

        ttk.Label(write_frame, text="Value:").grid(row=0, column=2, padx=5)
        self.reg_value = ttk.Entry(write_frame, width=10)
        self.reg_value.insert(0, "1")
        self.reg_value.grid(row=0, column=3, padx=5)

        self.write_btn = ttk.Button(write_frame, text="Write", command=self.write_register)
        self.write_btn.grid(row=0, column=4, padx=5)

        # Data Display Frame
        data_frame = ttk.Frame(self)
        data_frame.pack(fill=tk.X, pady=5)

        self.humidity_var = tk.StringVar(value="---%")
        self.temp_var = tk.StringVar(value="---°C")
        self.ph_var = tk.StringVar(value="---")

        ttk.Label(data_frame, text="Humidity:").grid(row=0, column=0, padx=5)
        ttk.Label(data_frame, textvariable=self.humidity_var, font=('Segoe UI', 12, 'bold')).grid(row=0, column=1, padx=5)

        ttk.Label(data_frame, text="Temperature:").grid(row=0, column=2, padx=5)
        ttk.Label(data_frame, textvariable=self.temp_var, font=('Segoe UI', 12, 'bold')).grid(row=0, column=3, padx=5)
        
        ttk.Label(data_frame, text="Config:").grid(row=0, column=4, padx=5)
        self.config_status = ttk.Label(data_frame, text="Current", foreground="green")
        self.config_status.grid(row=0, column=5, padx=5)

        # Pending displays
        ttk.Label(data_frame, text="Pending Baud:").grid(row=0, column=6, padx=5)
        self.pending_baud_status = ttk.Label(data_frame, text="--", foreground="blue")
        self.pending_baud_status.grid(row=0, column=7, padx=5)

        ttk.Label(data_frame, text="Pending Slave:").grid(row=0, column=8, padx=5)
        self.pending_status = ttk.Label(data_frame, text=f"S:{self.pending_slave_id} B:{self.pending_baudrate}", foreground="blue")
        self.pending_status.grid(row=0, column=9, padx=5)

        # If this is an extended soil sensor, create grid + selectors + TX/RX frame
        if self.read_count >= 9:
            # Create a 3x3 grid of registers
            grid_frame = ttk.Frame(data_frame)
            grid_frame.grid(row=1, column=0, columnspan=10, pady=(6,0))
            self.register_names = [
                "Moisture (vol%)", "Temperature (°C)", "Conductivity (µS/cm)",
                "pH", "Nitrogen (mg/kg)", "Phosphate (mg/kg)",
                "Potassium (mg/kg)", "Salinity", "TDS"
            ]
            self.register_units = ["%", "°C", "µS/cm", "", "mg/kg", "mg/kg", "mg/kg", "", ""]
            self.reg_labels = []
            for i in range(9):
                r = i // 3
                c = (i % 3) * 2
                name = self.register_names[i]
                lbl_name = ttk.Label(grid_frame, text=f"{i}: {name}")
                lbl_val = ttk.Label(grid_frame, text="---", font=('Segoe UI', 12, 'bold'))
                lbl_name.grid(row=r, column=c, sticky='w', padx=4, pady=2)
                lbl_val.grid(row=r, column=c+1, sticky='w', padx=4, pady=2)
                self.reg_labels.append((lbl_name, lbl_val))

            # selectors
            sel_frame = ttk.Frame(data_frame)
            sel_frame.grid(row=2, column=0, columnspan=10, pady=(6,0))
            ttk.Label(sel_frame, text="Primary:").grid(row=0, column=0, padx=4)
            self.primary_var = tk.StringVar()
            self.primary_cb = ttk.Combobox(sel_frame, textvariable=self.primary_var, values=[f"{i}: {n}" for i,n in enumerate(self.register_names)], width=30)
            self.primary_cb.current(0)
            self.primary_cb.grid(row=0, column=1, padx=4)

            ttk.Label(sel_frame, text="Secondary:").grid(row=0, column=2, padx=4)
            self.secondary_var = tk.StringVar()
            self.secondary_cb = ttk.Combobox(sel_frame, textvariable=self.secondary_var, values=[f"{i}: {n}" for i,n in enumerate(self.register_names)], width=30)
            self.secondary_cb.current(1)
            self.secondary_cb.grid(row=0, column=3, padx=4)

            disp_frame = ttk.Frame(data_frame)
            disp_frame.grid(row=3, column=0, columnspan=10, pady=(6,0))
            self.primary_display = ttk.Label(disp_frame, text="--", font=('Segoe UI', 14, 'bold'), foreground='blue')
            self.secondary_display = ttk.Label(disp_frame, text="--", font=('Segoe UI', 14, 'bold'), foreground='green')
            self.primary_display.grid(row=0, column=0, padx=10)
            self.secondary_display.grid(row=0, column=1, padx=10)

            # TX/RX Frame Display
            txrx_frame = ttk.LabelFrame(self, text="Modbus TX/RX Frames", padding=5)
            txrx_frame.pack(fill=tk.BOTH, expand=True, pady=5)

            scroll_container = ttk.Frame(txrx_frame)
            scroll_container.pack(fill=tk.BOTH, expand=True)

            scrollbar = ttk.Scrollbar(scroll_container)
            scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

            self.txrx_text = tk.Text(scroll_container, font=('Courier New', 9), wrap='none', height=12, yscrollcommand=scrollbar.set)
            self.txrx_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
            scrollbar.config(command=self.txrx_text.yview)

            self.txrx_text.insert('1.0', "(Waiting for data...)")

    def toggle_sensor(self):
        if not self.running:
            self.start_sensor()
        else:
            self.stop_sensor()

    def start_sensor(self):
        try:
            if not self.shared_port.connected:
                self.status.config(text="Error", foreground="red")
                messagebox.showerror("Error", f"COM port chưa kết nối")
                return False
            
            self.running = True
            self.start_btn.config(text="Stop")
            self.status.config(text="Active", foreground="green")
            
            self.use_pending_config = False
            self.config_status.config(text="Current", foreground="green")
            
            print(f"[Sensor {self.sensor_id}] Bắt đầu đọc với Slave ID: {int(self.slave_id.get())}")
            
            return True
        except Exception as e:
            self.status.config(text="Error", foreground="red")
            messagebox.showerror("Sensor Error", f"Sensor {self.sensor_id}: {str(e)}")
            return False

    def stop_sensor(self):
        self.running = False
        self.status.config(text="Stopped", foreground="red")
        self.start_btn.config(text="Start")
        self.use_pending_config = False
        self.config_status.config(text="Current", foreground="green")

    def read_sensor(self):
        try:
            if not self.running:
                return None

            slave_id = int(self.slave_id.get())
            # build request using this panel's read_count
            req = self.build_read_request(slave_id, REG_READ_START, self.read_count)

            print(f"[Sensor {self.sensor_id}] Gửi request: Slave={slave_id}, Req={req.hex()}")

            # Store TX frame for sending to server
            self.last_tx_frame = req.hex()

            # show TX frame if available
            try:
                tx_content = self.format_tx_frame(req)
                if hasattr(self, 'txrx_text'):
                    self.txrx_text.delete('1.0','end')
                    self.txrx_text.insert('1.0', tx_content)
            except Exception:
                pass

            response = self.shared_port.transceive(req, timeout_ms=500)

            print(f"[Sensor {self.sensor_id}] Response: {response.hex() if response else 'EMPTY'} (length={len(response) if response else 0})")
            
            # Store RX frame for sending to server
            if response:
                self.last_rx_frame = response.hex()
            else:
                self.last_rx_frame = None

            if response and len(response) >= 5 + 2 * self.read_count:
                # CRC check
                body = response[:-2]
                ok_crc = (self.calculate_crc16(body) == response[-2:])

                # Display RX frame
                try:
                    rx_content = self.format_rx_frame(response, ok_crc)
                    if hasattr(self, 'txrx_text'):
                        self.txrx_text.insert(tk.END, "\n\n" + rx_content)
                except Exception:
                    pass

                data = response[3:3 + 2 * self.read_count]
                regs = [ (data[i]<<8) | data[i+1] for i in range(0, len(data), 2) ]

                if self.read_count >= 9 and len(regs) >= 9:
                    vals = {}
                    vals['moisture'] = regs[0] / 10.0
                    tr = regs[1]
                    if tr & 0x8000:
                        tr = -((~tr & 0xFFFF) + 1)
                    vals['temperature'] = tr / 10.0
                    vals['conductivity'] = regs[2]
                    vals['ph'] = regs[3] / 10.0
                    vals['nitrogen'] = regs[4]
                    vals['phosphate'] = regs[5]
                    vals['potassium'] = regs[6]
                    vals['salinity'] = regs[7]
                    vals['tds'] = regs[8]

                    for i in range(9):
                        name_lbl, val_lbl = self.reg_labels[i]
                        display = '---'
                        unit = self.register_units[i] if i < len(self.register_units) else ''
                        if i == 0:
                            display = f"{vals['moisture']:.1f}{unit}"
                        elif i == 1:
                            display = f"{vals['temperature']:.1f}{unit}"
                        elif i == 2:
                            display = f"{vals['conductivity']}{unit}"
                        elif i == 3:
                            display = f"{vals['ph']:.1f}{unit}"
                        elif i == 4:
                            display = f"{vals['nitrogen']}{unit}"
                        elif i == 5:
                            display = f"{vals['phosphate']}{unit}"
                        elif i == 6:
                            display = f"{vals['potassium']}{unit}"
                        elif i == 7:
                            display = f"{vals['salinity']}{unit}"
                        elif i == 8:
                            display = f"{vals['tds']}{unit}"
                        try:
                            val_lbl.config(text=display)
                        except Exception:
                            pass

                    try:
                        p_idx = int(self.primary_var.get().split(':',1)[0])
                    except Exception:
                        p_idx = 0
                    try:
                        s_idx = int(self.secondary_var.get().split(':',1)[0])
                    except Exception:
                        s_idx = 1

                    def val_str(idx):
                        if idx == 0: return f"{vals['moisture']:.1f} {self.register_units[idx]}"
                        if idx == 1: return f"{vals['temperature']:.1f} {self.register_units[idx]}"
                        if idx == 2: return f"{vals['conductivity']} {self.register_units[idx]}"
                        if idx == 3: return f"{vals['ph']:.1f} {self.register_units[idx]}"
                        if idx == 4: return f"{vals['nitrogen']} {self.register_units[idx]}"
                        if idx == 5: return f"{vals['phosphate']} {self.register_units[idx]}"
                        if idx == 6: return f"{vals['potassium']} {self.register_units[idx]}"
                        if idx == 7: return f"{vals['salinity']} {self.register_units[idx]}"
                        if idx == 8: return f"{vals['tds']} {self.register_units[idx]}"
                        return '---'

                    self.primary_display.config(text=val_str(p_idx))
                    self.secondary_display.config(text=val_str(s_idx))

                    self.status.config(text="OK", foreground="green")
                    vals['timestamp'] = datetime.now().isoformat()
                    return vals

                if self.read_count >= 4 and len(regs) >= 4:
                    moisture = regs[0] / 10.0
                    temp_raw = regs[1]
                    if temp_raw & 0x8000:
                        temp_raw = -((~temp_raw & 0xFFFF) + 1)
                    temperature = temp_raw / 10.0
                    ph = regs[3] / 10.0

                    self.humidity_var.set(f"{moisture:.1f}%")
                    self.temp_var.set(f"{temperature:.1f}°C")
                    self.ph_var.set(f"{ph:.1f}")
                    self.status.config(text="OK", foreground="green")

                    return {"moisture": moisture, "temperature": temperature, "ph": ph}
                elif len(regs) >= 2:
                    humidity = regs[0] / 10.0
                    temp_raw = regs[1]
                    if temp_raw & 0x8000:
                        temp_raw = -((~temp_raw & 0xFFFF) + 1)
                    temperature = temp_raw / 10.0

                    self.humidity_var.set(f"{humidity:.1f}%")
                    self.temp_var.set(f"{temperature:.1f}°C")
                    self.status.config(text="OK", foreground="green")

                    return {"humidity": humidity, "temperature": temperature}
                else:
                    self.status.config(text="No data", foreground="orange")
                    return None
            else:
                self.status.config(text="No response", foreground="orange")
                if hasattr(self, 'txrx_text'):
                    self.txrx_text.insert(tk.END, "\n\n(No/short response)")
                return None

        except Exception as e:
            self.status.config(text="Error", foreground="red")
            print(f"[Sensor {self.sensor_id}] Error: {str(e)}")
            return None

    def write_register(self):
        try:
            if not self.running:
                messagebox.showwarning("Warning", f"Sensor {self.sensor_id} chưa được kích hoạt")
                return False

            slave_id = int(self.slave_id.get())
            
            reg = int(self.reg_addr.get(), 16) if self.reg_addr.get().startswith("0x") else int(self.reg_addr.get())
            value = int(self.reg_value.get())

            req = self.build_write_request(slave_id, reg, value)
            response = self.shared_port.transceive(req, timeout_ms=200)

            print(f"[Sensor {self.sensor_id}] Write response: {response.hex() if response else 'EMPTY'} (length={len(response) if response else 0})")

            if response and len(response) == 8:
                if reg == 0x07D0:  # Slave ID register
                    self.pending_slave_id = value
                    self.status.config(text=f"Write OK (Slave pending: {value})", foreground="green")
                    self.use_pending_config = False
                    self.config_status.config(text="Pending", foreground="orange")
                    self.pending_status.config(text=f"S:{self.pending_slave_id} B:{self.pending_baudrate}", foreground="blue")
                    print(f"[Sensor {self.sensor_id}] Cập nhật pending Slave ID: {value}")
                    return True

                elif reg == 0x07D1:  # Baudrate register (code)
                    baud_code = value
                    BAUD_MAP_REVERSE = {1: 4800, 2: 9600, 3: 19200, 4: 38400}
                    actual_baud = BAUD_MAP_REVERSE.get(baud_code, value)
                    self.pending_baudrate = actual_baud
                    self.status.config(text=f"Write OK (Baud pending: {actual_baud})", foreground="green")
                    self.use_pending_config = False
                    self.config_status.config(text="Pending", foreground="orange")
                    self.pending_baud_status.config(text=f"{self.pending_baudrate}", foreground="blue")
                    self.pending_status.config(text=f"S:{self.pending_slave_id} B:{self.pending_baudrate}", foreground="blue")
                    print(f"[Sensor {self.sensor_id}] Cập nhật pending Baudrate: {actual_baud} (code={baud_code})")
                    return True

                else:
                    self.status.config(text="Write OK", foreground="green")
                    return True
            else:
                self.status.config(text="Write failed", foreground="orange")
                return False
        except Exception as e:
            self.status.config(text="Write Error", foreground="red")
            print(f"[Sensor {self.sensor_id}] Write Error: {str(e)}")
            return False

    def update_configuration(self):
        try:
            if not self.running:
                return False, "Cảm biến chưa được kích hoạt"

            new_slave_id = self.pending_slave_id
            new_baudrate = self.pending_baudrate

            print(f"[Sensor {self.sensor_id}] Sử dụng pending config: Slave ID={new_slave_id}, Baud={new_baudrate}")

            self.stop_sensor()

            self.slave_id.delete(0, tk.END)
            self.slave_id.insert(0, str(new_slave_id))

            self.current_slave_id = new_slave_id
            self.current_baudrate = new_baudrate

            self.use_pending_config = True

            if self.start_sensor():
                self.config_status.config(text="Updated", foreground="green")
                self.status.config(text="Updated config", foreground="green")
                self.pending_status.config(text=f"S:{self.pending_slave_id} B:{self.pending_baudrate}", foreground="blue")
                self.pending_baud_status.config(text=f"{self.pending_baudrate}", foreground="blue")
                print(f"[Sensor {self.sensor_id}] Cập nhật thành công: Slave={new_slave_id}, Baud={new_baudrate}")
                return True, f"Cập nhật thành công: Slave={new_slave_id}, Baud={new_baudrate}"
            else:
                return False, "Cập nhật thất bại"

        except Exception as e:
            self.status.config(text="Update Error", foreground="red")
            print(f"[Sensor {self.sensor_id}] Update Error: {str(e)}")
            return False, f"Lỗi cập nhật: {str(e)}"

    def build_read_request(self, slave, start, count):
        req = struct.pack('>BBHH', slave, 0x03, start, count)
        return req + self.calculate_crc16(req)

    def build_write_request(self, slave, reg, value):
        req = struct.pack('>BBHH', slave, 0x06, reg, value)
        return req + self.calculate_crc16(req)

    def calculate_crc16(self, data):
        crc = 0xFFFF
        for b in data:
            crc ^= b
            for _ in range(8):
                if crc & 0x0001:
                    crc = (crc >> 1) ^ 0xA001
                else:
                    crc >>= 1
        return struct.pack('<H', crc)

    def format_tx_frame(self, req: bytes) -> str:
        try:
            baud = self.shared_port.baudrate if self.shared_port else 9600
        except Exception:
            baud = 9600
        def hexstr(b: bytes) -> str:
            return ' '.join(f'{x:02X}' for x in b)
        def bytebits(v: int) -> str:
            return f'{v:08b}'
        def frame_bits(nbytes: int) -> int:
            return nbytes * 11
        def frame_time_ms(nbytes: int, baud: int) -> float:
            return frame_bits(nbytes) * 1000.0 / baud

        labels = ["Slave","Function Code","Data Bytes (variable)","CRC Low","CRC High"]
        header = "Modbus RTU Frame Structure (TX):\n"
        lines = [header]
        lines.append("• Byte-by-Byte Analysis\n" + '-'*80 + '\n')

        fields = [
            (0, "Slave Address", f"Device ID = {req[0]}"),
            (1, "Function Code", f"0x{req[1]:02X}"),
        ]
        for idx, label, note in fields:
            b = req[idx]
            lines.append(f"[{idx:02d}] 0x{b:02X}  {bytebits(b)}   {label:28} {note}\n")

        lines.append("\n• CRC Validation\n" + '-'*80 + '\n')
        lines.append(f"Body: {hexstr(req[:-2])}\n")
        calc_crc = self.calculate_crc16(req[:-2])
        lines.append(f"Calculated CRC: {hexstr(calc_crc)}\n")
        lines.append(f"Received CRC:   {hexstr(req[-2:])}\n")
        lines.append("Status: ✓ VALID\n\n")

        lines.append("• Transmission Time\n" + '-'*80 + '\n')
        lines.append(f"Total bits: {frame_bits(len(req))}  ( {len(req)} bytes × 11 )\n")
        lines.append(f"Time: ≈ {frame_time_ms(len(req), baud):.2f} ms\n")

        return ''.join(lines)

    def format_rx_frame(self, resp: bytes, ok_crc: bool) -> str:
        try:
            baud = self.shared_port.baudrate if self.shared_port else 9600
        except Exception:
            baud = 9600
        def hexstr(b: bytes) -> str:
            return ' '.join(f'{x:02X}' for x in b)
        def bytebits(v: int) -> str:
            return f'{v:08b}'
        def frame_bits(nbytes: int) -> int:
            return nbytes * 11
        def frame_time_ms(nbytes: int, baud: int) -> float:
            return frame_bits(nbytes) * 1000.0 / baud

        header = "Modbus RTU Frame Structure (RX):\n"
        lines = [header]
        lines.append("• Byte-by-Byte Analysis\n" + '-'*80 + '\n')

        if len(resp) >= 3:
            lines.append(f"[00] 0x{resp[0]:02X}  {bytebits(resp[0])}   Slave Address\n")
            lines.append(f"[01] 0x{resp[1]:02X}  {bytebits(resp[1])}   Function Code\n")
            lines.append(f"[02] 0x{resp[2]:02X}  {bytebits(resp[2])}   Byte Count\n")

        bc = resp[2] if len(resp)>=3 else 0
        data = resp[3:3+bc]

        for i, b in enumerate(data):
            if self.read_count >= 9:
                if i in (0,1): label = "Moisture"
                elif i in (2,3): label = "Temperature"
                elif i in (4,5): label = "Conductivity"
                elif i in (6,7): label = "pH"
                elif i in (8,9): label = "Nitrogen"
                elif i in (10,11): label = "Phosphate"
                elif i in (12,13): label = "Potassium"
                elif i in (14,15): label = "Salinity"
                elif i in (16,17): label = "TDS"
                else: label = ""
            elif self.read_count >= 4:
                if i in (0,1): label = "Moisture"
                elif i in (2,3): label = "Temperature"
                elif i in (4,5): label = "Conductivity"
                elif i in (6,7): label = "pH"
                else: label = ""
            else:
                if i in (0,1): label = "Humidity"
                elif i in (2,3): label = "Temperature"
                else: label = ""

            lines.append(f"[{i+3:02d}] 0x{b:02X}  {bytebits(b)}   Data[{i}] {label}\n")

        lines.append(f"[{len(resp)-2:02d}] 0x{resp[-2]:02X}  {bytebits(resp[-2])}   CRC Low Byte  ({'OK' if ok_crc else 'BAD'})\n")
        lines.append(f"[{len(resp)-1:02d}] 0x{resp[-1]:02X}  {bytebits(resp[-1])}   CRC High Byte\n")

        lines.append("\n• CRC Validation\n" + '-'*80 + '\n')
        lines.append(f"Body: {hexstr(resp[:-2])}\n")
        calc_crc = self.calculate_crc16(resp[:-2])
        lines.append(f"Calculated CRC: {hexstr(calc_crc)}\n")
        lines.append(f"Received CRC:   {hexstr(resp[-2:])}\n")
        lines.append(f"Status: {'✓ VALID' if ok_crc else '✗ INVALID'}\n\n")

        lines.append("• Transmission Time\n" + '-'*80 + '\n')
        lines.append(f"Total bits: {frame_bits(len(resp))}  ( {len(resp)} bytes × 11 )\n")
        lines.append(f"Time: ≈ {frame_time_ms(len(resp), baud):.2f} ms\n")

        return ''.join(lines)

class DualSensorClient:
    def __init__(self, root):
        self.root = root
        self.root.title("Triple Sensor Client - Shared COM Port")
        self.root.geometry("1200x1000")

        self.socket_client = None
        self.server_connected = False
        self.shared_port = None
        self.setup_gui()

    def setup_gui(self):
        # COM Port Connection Frame
        com_frame = ttk.LabelFrame(self.root, text="COM Port Configuration", padding=10)
        com_frame.pack(fill=tk.X, padx=5, pady=5)

        ttk.Label(com_frame, text="COM Port:").grid(row=0, column=0, padx=5)
        self.com_port = ttk.Entry(com_frame, width=10)
        self.com_port.insert(0, "COM3")
        self.com_port.grid(row=0, column=1, padx=5)

        ttk.Label(com_frame, text="Baud Rate:").grid(row=0, column=2, padx=5)
        self.baud_rate = ttk.Entry(com_frame, width=8)
        self.baud_rate.insert(0, "9600")
        self.baud_rate.grid(row=0, column=3, padx=5)

        self.com_connect_btn = ttk.Button(com_frame, text="Connect", command=self.connect_com)
        self.com_connect_btn.grid(row=0, column=4, padx=5)

        self.com_status = ttk.Label(com_frame, text="Disconnected", foreground="red")
        self.com_status.grid(row=0, column=5, padx=15)

        # Server Connection Frame
        server_frame = ttk.LabelFrame(self.root, text="Server Connection", padding=10)
        server_frame.pack(fill=tk.X, padx=5, pady=5)

        ttk.Label(server_frame, text="Server IP:").grid(row=0, column=0, padx=5)
        self.server_ip = ttk.Entry(server_frame, width=15)
        self.server_ip.insert(0, "192.168.137.1")
        self.server_ip.grid(row=0, column=1, padx=5)

        ttk.Label(server_frame, text="Port:").grid(row=0, column=2, padx=5)
        self.server_port = ttk.Entry(server_frame, width=7)
        self.server_port.insert(0, "65432")
        self.server_port.grid(row=0, column=3, padx=5)

        self.connect_btn = ttk.Button(server_frame, text="Connect", command=self.connect_server)
        self.connect_btn.grid(row=0, column=4, padx=5)

        self.server_status = ttk.Label(server_frame, text="Disconnected", foreground="red")
        self.server_status.grid(row=0, column=5, padx=20)

        # Sensors Frame
        sensors_frame = ttk.Frame(self.root)
        sensors_frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        
        self.sensors = {}
        # Create three sensor panels (Sensor 1, Sensor 2, Sensor 3)
        for sensor_id in [1, 2, 3]:
            if sensor_id == 3:
                # sensor 3 is the soil/extended sensor
                self.sensors[sensor_id] = SensorPanel(sensors_frame, sensor_id, None, read_count=9)
            else:
                self.sensors[sensor_id] = SensorPanel(sensors_frame, sensor_id, None, read_count=2)
            self.sensors[sensor_id].pack(fill=tk.X, pady=5)

        # Log Console
        log_frame = ttk.LabelFrame(self.root, text="Log Console", padding=10)
        log_frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

        self.log_text = scrolledtext.ScrolledText(log_frame, height=10)
        self.log_text.pack(fill=tk.BOTH, expand=True)

        # Start reading thread
        self.running = True
        threading.Thread(target=self.read_sensors_loop, daemon=True).start()

    def log(self, message):
        self.log_text.insert(tk.END, f"{datetime.now().strftime('%H:%M:%S')} - {message}\n")
        self.log_text.see(tk.END)

    def connect_com(self):
        if not self.shared_port or not self.shared_port.connected:
            try:
                com = self.com_port.get()
                baudrate = int(self.baud_rate.get())
                
                self.shared_port = SharedSerialPort(com, baudrate)
                if self.shared_port.connect():
                    self.com_connect_btn.config(text="Disconnect")
                    self.com_status.config(text="Connected", foreground="green")
                    self.log(f"Kết nối {com} @ {baudrate} baud thành công")
                    
                    # Gán shared_port cho các sensor
                    for sensor in self.sensors.values():
                        sensor.shared_port = self.shared_port
                else:
                    self.com_status.config(text="Error", foreground="red")
                    self.log(f"Lỗi kết nối {com}")
            except Exception as e:
                self.log(f"Lỗi COM: {e}")
                messagebox.showerror("Error", str(e))
                self.com_status.config(text="Error", foreground="red")
        else:
            self.disconnect_com()

    def disconnect_com(self):
        for sensor in self.sensors.values():
            sensor.stop_sensor()
        
        if self.shared_port:
            self.shared_port.disconnect()
        
        self.com_connect_btn.config(text="Connect")
        self.com_status.config(text="Disconnected", foreground="red")
        self.log("Ngắt kết nối COM port")

    def connect_server(self):
        if not self.server_connected:
            try:
                self.socket_client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                self.socket_client.connect((self.server_ip.get(), int(self.server_port.get())))
                self.server_connected = True
                self.connect_btn.config(text="Disconnect")
                self.server_status.config(text="Connected", foreground="green")
                self.log("Kết nối server thành công")

                threading.Thread(target=self.receive_server_commands, daemon=True).start()
            except Exception as e:
                self.log(f"Lỗi kết nối server: {e}")
                messagebox.showerror("Connection Error", str(e))
        else:
            self.disconnect_server()

    def disconnect_server(self):
        if self.socket_client:
            try:
                self.socket_client.close()
            except:
                pass
        self.server_connected = False
        self.connect_btn.config(text="Connect")
        self.server_status.config(text="Disconnected", foreground="red")
        self.log("Ngắt kết nối server")

    def read_sensors_loop(self):
        while self.running:
            def _slave_of(item):
                try:
                    return int(item[1].slave_id.get())
                except Exception:
                    return item[1].sensor_id

            for sensor_id, sensor in sorted(self.sensors.items(), key=_slave_of):
                if sensor.running and sensor.shared_port and sensor.shared_port.connected:
                    data = sensor.read_sensor()
                    if data and self.server_connected:
                        try:
                            # Build payload based on sensor type
                            payload = {
                                "sensor_id": sensor_id,
                                "timestamp": datetime.now().isoformat()
                            }
                            
                            # Sensor 3: soil sensor (9 registers)
                            if sensor_id == 3 and sensor.read_count >= 9:
                                payload.update({
                                    "moisture": data.get("moisture"),
                                    "temperature": data.get("temperature"),
                                    "conductivity": data.get("conductivity"),
                                    "ph": data.get("ph"),
                                    "nitrogen": data.get("nitrogen"),
                                    "phosphate": data.get("phosphate"),
                                    "potassium": data.get("potassium"),
                                    "salinity": data.get("salinity"),
                                    "tds": data.get("tds")
                                })
                            # Sensors 1-2: humidity sensors (2 registers)
                            else:
                                payload.update({
                                    "humidity": data.get("humidity"),
                                    "temperature": data.get("temperature")
                                })
                            
                            # Include TX/RX frames if available
                            if hasattr(sensor, 'last_tx_frame'):
                                payload["tx_frame"] = sensor.last_tx_frame
                            if hasattr(sensor, 'last_rx_frame'):
                                payload["rx_frame"] = sensor.last_rx_frame
                            
                            self.socket_client.sendall(json.dumps(payload).encode())
                        except Exception as e:
                            self.log(f"Lỗi gửi dữ liệu: {e}")
                            self.disconnect_server()

                    # small delay between polls to avoid bus contention
                    time.sleep(0.02)
            time.sleep(READ_INTERVAL)

    def receive_server_commands(self):
        while self.server_connected:
            try:
                data = self.socket_client.recv(1024)
                if not data:
                    break

                command = json.loads(data.decode())
                
                if command.get("command") == UPDATE_CONFIG:
                    sensor_id = command.get("sensor_id")
                    if sensor_id in self.sensors:
                        sensor = self.sensors[sensor_id]
                        self.log(f"Nhận yêu cầu cập nhật cấu hình Sensor {sensor_id}")
                        
                        success, message = sensor.update_configuration()
                        
                        response = {
                            "command_response": "Configuration update",
                            "sensor_id": sensor_id,
                            "status": "OK" if success else "ERROR",
                            "message": message,
                            "timestamp": datetime.now().isoformat()
                        }
                        self.socket_client.sendall(json.dumps(response).encode())
                        self.log(message)
                
                # ← THÊM: Xử lý lệnh ghi 0x07D1 (Baudrate)
                elif command.get("command") == "write_register":
                    sensor_id = command.get("sensor_id")
                    reg_addr = command.get("register")
                    value = command.get("value")

                    if sensor_id in self.sensors:
                        sensor = self.sensors[sensor_id]
                        
                        # Log lệnh
                        if reg_addr == 0x07D0:
                            self.log(f"Lệnh ghi Sensor {sensor_id}: Slave ID = {value}")
                        elif reg_addr == 0x07D1:
                            # Chuyển đổi code → baudrate
                            BAUD_MAP_REVERSE = {1: 4800, 2: 9600, 3: 19200, 4: 38400}
                            actual_baud = BAUD_MAP_REVERSE.get(value, 9600)
                            self.log(f"Lệnh ghi Sensor {sensor_id}: Baudrate = {actual_baud} baud (code={value})")
                        else:
                            self.log(f"Lệnh ghi Sensor {sensor_id}: Reg=0x{reg_addr:04X}, Value={value}")

                        # Điền vào UI
                        sensor.reg_addr.delete(0, tk.END)
                        sensor.reg_addr.insert(0, f"0x{reg_addr:04X}")
                        sensor.reg_value.delete(0, tk.END)
                        sensor.reg_value.insert(0, str(value))

                        # Ghi thanh ghi
                        success = sensor.write_register()

                        response = {
                            "command_response": "Write successful" if success else "Write failed",
                            "status": "OK" if success else "ERROR",
                            "timestamp": datetime.now().isoformat()
                        }
                        self.socket_client.sendall(json.dumps(response).encode())

            except Exception as e:
                self.log(f"Lỗi giao tiếp server: {e}")
                break

        self.disconnect_server()

    def stop_all(self):
        self.running = False
        self.disconnect_com()
        self.disconnect_server()

def main():
    root = tk.Tk()
    app = DualSensorClient(root)
    root.protocol("WM_DELETE_WINDOW", lambda: (app.stop_all(), root.destroy()))
    root.mainloop()

if __name__ == "__main__":
    main()