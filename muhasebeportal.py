import streamlit as st
import pandas as pd
import numpy as np
import sqlite3
import matplotlib.pyplot as plt
import seaborn as sns
from datetime import datetime, date, timedelta
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import io

BOT_EMAIL = "rudares.faturabot@gmail.com"
BOT_PASSWORD = "vcqu qnlf jnnm absq"
BOT_SMTP_SERVER = "smtp.gmail.com"
BOT_SMTP_PORT = 587

st.set_page_config(
    page_title="Balkır Muhasebe",
    page_icon="💼",
    layout="wide",
    initial_sidebar_state="expanded"
)

sns.set_theme(style="whitegrid", palette="muted")
plt.rcParams['font.sans-serif'] = 'DejaVu Sans'
plt.rcParams['axes.edgecolor'] = '#cccccc'
plt.rcParams['axes.linewidth'] = 0.8

DB_FILE = "muhasebe.db"

def get_db_connection():
    conn = sqlite3.connect(DB_FILE, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn

def init_database():
    conn = get_db_connection()
    cursor = conn.cursor()
    
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS sirketler (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sirket_unvani TEXT NOT NULL,
            yetkili_adi TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            sifre TEXT NOT NULL,
            vergi_no TEXT,
            vergi_dairesi TEXT,
            telefon TEXT,
            adres TEXT,
            kayit_tarihi DATE NOT NULL,
            smtp_server TEXT DEFAULT 'smtp.gmail.com',
            smtp_port INTEGER DEFAULT 587,
            smtp_email TEXT,
            smtp_password TEXT
        )
    """)
    
    cursor.execute("PRAGMA table_info(sirketler)")
    s_cols = [r[1] for r in cursor.fetchall()]
    if 'smtp_server' not in s_cols:
        cursor.execute("ALTER TABLE sirketler ADD COLUMN smtp_server TEXT DEFAULT 'smtp.gmail.com'")
    if 'smtp_port' not in s_cols:
        cursor.execute("ALTER TABLE sirketler ADD COLUMN smtp_port INTEGER DEFAULT 587")
    if 'smtp_email' not in s_cols:
        cursor.execute("ALTER TABLE sirketler ADD COLUMN smtp_email TEXT")
    if 'smtp_password' not in s_cols:
        cursor.execute("ALTER TABLE sirketler ADD COLUMN smtp_password TEXT")

    cursor.execute("PRAGMA table_info(faturalar)")
    f_cols = [r[1] for r in cursor.fetchall()]
    if f_cols and 'sirket_id' not in f_cols:
        cursor.execute("DROP TABLE faturalar")

    cursor.execute("PRAGMA table_info(musteriler)")
    m_cols = [r[1] for r in cursor.fetchall()]
    if m_cols and 'sirket_id' not in m_cols:
        cursor.execute("DROP TABLE musteriler")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS musteriler (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sirket_id INTEGER NOT NULL,
            unvan TEXT NOT NULL,
            adres TEXT NOT NULL,
            telefon TEXT,
            email TEXT,
            vergi_no TEXT,
            kayit_tarihi DATE NOT NULL,
            FOREIGN KEY (sirket_id) REFERENCES sirketler (id)
        )
    """)
    
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS stoklar (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sirket_id INTEGER NOT NULL,
            urun_kodu TEXT,
            urun_adi TEXT NOT NULL,
            kategori TEXT,
            birim TEXT NOT NULL DEFAULT 'Adet',
            stok_miktari REAL NOT NULL DEFAULT 0,
            alis_fiyati REAL DEFAULT 0,
            satis_fiyati REAL NOT NULL DEFAULT 0,
            kdv_orani INTEGER NOT NULL DEFAULT 20,
            aciklama TEXT,
            kayit_tarihi DATE NOT NULL,
            FOREIGN KEY (sirket_id) REFERENCES sirketler (id)
        )
    """)
    
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS faturalar (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sirket_id INTEGER NOT NULL,
            stok_id INTEGER,
            fatura_no TEXT UNIQUE NOT NULL,
            fatura_turu TEXT NOT NULL,
            musteri_id INTEGER NOT NULL,
            musteri_unvani TEXT NOT NULL,
            musteri_adresi TEXT,
            musteri_email TEXT,
            fatura_tarihi DATE NOT NULL,
            vade_tarihi DATE NOT NULL,
            urun_hizmet TEXT NOT NULL,
            miktar REAL NOT NULL,
            birim_fiyat REAL NOT NULL,
            kdv_orani INTEGER NOT NULL,
            matrah REAL NOT NULL,
            kdv_tutari REAL NOT NULL,
            toplam_tutar REAL NOT NULL,
            durum TEXT NOT NULL,
            aciklama TEXT,
            FOREIGN KEY (sirket_id) REFERENCES sirketler (id),
            FOREIGN KEY (musteri_id) REFERENCES musteriler (id),
            FOREIGN KEY (stok_id) REFERENCES stoklar (id)
        )
    """)
    
    cursor.execute("PRAGMA table_info(faturalar)")
    f_cols_updated = [r[1] for r in cursor.fetchall()]
    if 'stok_id' not in f_cols_updated:
        cursor.execute("ALTER TABLE faturalar ADD COLUMN stok_id INTEGER DEFAULT NULL")
    if 'musteri_email' not in f_cols_updated:
        cursor.execute("ALTER TABLE faturalar ADD COLUMN musteri_email TEXT DEFAULT ''")

    conn.commit()
    conn.close()

init_database()

def get_invoices_df(sirket_id):
    conn = get_db_connection()
    query = """
        SELECT id, sirket_id, stok_id, fatura_no, fatura_turu, musteri_id, musteri_unvani, musteri_adresi, musteri_email,
               fatura_tarihi, vade_tarihi, urun_hizmet, miktar, birim_fiyat, kdv_orani,
               matrah, kdv_tutari, toplam_tutar, durum, aciklama
        FROM faturalar
        WHERE sirket_id = ?
        ORDER BY fatura_tarihi DESC
    """
    df = pd.read_sql_query(query, conn, params=(sirket_id,))
    conn.close()
    if not df.empty:
        df['fatura_tarihi'] = pd.to_datetime(df['fatura_tarihi'])
        df['vade_tarihi'] = pd.to_datetime(df['vade_tarihi'])
    return df

def get_customers_df(sirket_id):
    conn = get_db_connection()
    query = "SELECT * FROM musteriler WHERE sirket_id = ? ORDER BY unvan ASC"
    df = pd.read_sql_query(query, conn, params=(sirket_id,))
    conn.close()
    return df

def get_stocks_df(sirket_id):
    conn = get_db_connection()
    query = "SELECT * FROM stoklar WHERE sirket_id = ? ORDER BY urun_adi ASC"
    df = pd.read_sql_query(query, conn, params=(sirket_id,))
    conn.close()
    return df

def generate_invoice_number(sirket_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) FROM faturalar WHERE sirket_id = ?", (sirket_id,))
    count = cursor.fetchone()[0] + 1
    conn.close()
    year = datetime.now().year
    return f"FTR-{year}-{count:04d}"

def generate_stock_code(sirket_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) FROM stoklar WHERE sirket_id = ?", (sirket_id,))
    count = cursor.fetchone()[0] + 1
    conn.close()
    return f"STK-{count:04d}"

def generate_printable_invoice_html(sirket, fatura):
    return f"""
    <!DOCTYPE html>
    <html>
    <head>
    <meta charset="utf-8">
    <style>
        .invoice-box {{
            max-width: 800px;
            margin: auto;
            padding: 30px;
            border: 2px solid #2c3e50;
            box-shadow: 0 0 10px rgba(0, 0, 0, 0.15);
            font-size: 14px;
            line-height: 22px;
            font-family: 'Helvetica Neue', 'Helvetica', Arial, sans-serif;
            color: #333;
            background: #fff;
        }}
        .invoice-header {{
            display: flex;
            justify-content: space-between;
            align-items: center;
            border-bottom: 2px solid #2c3e50;
            padding-bottom: 15px;
            margin-bottom: 20px;
        }}
        .invoice-title {{
            font-size: 24px;
            font-weight: bold;
            color: #2c3e50;
            letter-spacing: 1px;
        }}
        .invoice-parties {{
            display: flex;
            justify-content: space-between;
            margin-bottom: 25px;
        }}
        .party-box {{
            width: 48%;
            background: #fdfdfd;
            border: 1px solid #e2e8f0;
            border-radius: 6px;
            padding: 12px;
        }}
        .party-title {{
            font-weight: bold;
            font-size: 13px;
            color: #2980b9;
            text-transform: uppercase;
            border-bottom: 1px solid #e2e8f0;
            padding-bottom: 5px;
            margin-bottom: 8px;
        }}
        .table-items {{
            width: 100%;
            border-collapse: collapse;
            margin-bottom: 20px;
        }}
        .table-items th {{
            background: #2c3e50;
            color: #fff;
            padding: 10px;
            text-align: left;
            font-size: 13px;
        }}
        .table-items td {{
            padding: 10px;
            border-bottom: 1px solid #eee;
        }}
        .totals-box {{
            margin-left: auto;
            width: 300px;
            margin-bottom: 30px;
        }}
        .totals-row {{
            display: flex;
            justify-content: space-between;
            padding: 6px 0;
            border-bottom: 1px solid #eee;
        }}
        .grand-total {{
            font-size: 16px;
            font-weight: bold;
            color: #2c3e50;
            border-top: 2px solid #2c3e50;
            border-bottom: 2px solid #2c3e50;
            padding: 8px 0;
            margin-top: 5px;
        }}
        .stamp-area {{
            display: flex;
            justify-content: space-between;
            margin-top: 40px;
            padding-top: 15px;
            border-top: 1px dashed #cbd5e1;
        }}
        .stamp-box {{
            width: 45%;
            text-align: center;
            padding-top: 40px;
            border-top: 1px solid #94a3b8;
            font-size: 12px;
            color: #64748b;
        }}
        .print-btn-container {{
            text-align: center;
            margin-bottom: 20px;
        }}
        .btn-print {{
            background: #2980b9;
            color: white;
            border: none;
            padding: 10px 25px;
            font-size: 15px;
            font-weight: bold;
            border-radius: 6px;
            cursor: pointer;
        }}
        .btn-print:hover {{
            background: #1c5980;
        }}
        @media print {{
            .print-btn-container {{
                display: none !important;
            }}
            body {{
                background: none;
                margin: 0;
                padding: 0;
            }}
            .invoice-box {{
                border: none;
                box-shadow: none;
                padding: 0;
                max-width: 100%;
            }}
        }}
    </style>
    </head>
    <body>
        <div class="print-btn-container">
            <button class="btn-print" onclick="window.print()">🖨️ Faturayı Yazdır / PDF Olarak Kaydet</button>
        </div>
        <div class="invoice-box">
            <div class="invoice-header">
                <div>
                    <div class="invoice-title">E-ARŞİV FATURA</div>
                    <div style="font-size: 12px; color: #7f8c8d;">Fatura No: <strong>{fatura['fatura_no']}</strong></div>
                    <div style="font-size: 12px; color: #7f8c8d;">Düzenleme Tarihi: {fatura['fatura_tarihi']}</div>
                    <div style="font-size: 12px; color: #7f8c8d;">Vade Tarihi: {fatura['vade_tarihi']}</div>
                </div>
                <div style="text-align: right;">
                    <div style="font-size: 18px; font-weight: bold; color: #2c3e50;">{sirket['sirket_unvani']}</div>
                    <div style="font-size: 12px; color: #555;">VKN: {sirket.get('vergi_no') or '-'} | VD: {sirket.get('vergi_dairesi') or '-'}</div>
                    <div style="font-size: 12px; color: #555;">E-Posta: {sirket['email']}</div>
                    <div style="font-size: 12px; color: #555;">Tel: {sirket.get('telefon') or '-'}</div>
                </div>
            </div>

            <div class="invoice-parties">
                <div class="party-box">
                    <div class="party-title">DÜZENLEYEN ŞİRKET</div>
                    <div><strong>{sirket['sirket_unvani']}</strong></div>
                    <div>{sirket.get('adres') or 'Adres belirtilmedi'}</div>
                    <div>Yetkili: {sirket['yetkili_adi']}</div>
                </div>
                <div class="party-box">
                    <div class="party-title">SAYIN MÜŞTERİ</div>
                    <div><strong>{fatura['musteri_unvani']}</strong></div>
                    <div>{fatura.get('musteri_adresi') or 'Adres belirtilmedi'}</div>
                    <div>E-Posta: {fatura.get('musteri_email') or '-'}</div>
                </div>
            </div>

            <table class="table-items">
                <thead>
                    <tr>
                        <th style="width: 40px;">#</th>
                        <th>Mal / Hizmet Açıklaması</th>
                        <th style="text-align: right;">Miktar</th>
                        <th style="text-align: right;">Birim Fiyat</th>
                        <th style="text-align: right;">KDV</th>
                        <th style="text-align: right;">KDV Tutarı</th>
                        <th style="text-align: right;">Toplam Tutar</th>
                    </tr>
                </thead>
                <tbody>
                    <tr>
                        <td>1</td>
                        <td><strong>{fatura['urun_hizmet']}</strong></td>
                        <td style="text-align: right;">{fatura['miktar']} Adet</td>
                        <td style="text-align: right;">{fatura['birim_fiyat']:,.2f} ₺</td>
                        <td style="text-align: right;">%{fatura['kdv_orani']}</td>
                        <td style="text-align: right;">{fatura['kdv_tutari']:,.2f} ₺</td>
                        <td style="text-align: right;"><strong>{fatura['toplam_tutar']:,.2f} ₺</strong></td>
                    </tr>
                </tbody>
            </table>

            <div class="totals-box">
                <div class="totals-row">
                    <span>Mal/Hizmet Toplamı:</span>
                    <span>{fatura['matrah']:,.2f} ₺</span>
                </div>
                <div class="totals-row">
                    <span>Hesaplanan KDV (%{fatura['kdv_orani']}):</span>
                    <span>{fatura['kdv_tutari']:,.2f} ₺</span>
                </div>
                <div class="totals-row grand-total">
                    <span>ÖDENECEK TUTAR:</span>
                    <span style="color: #2980b9;">{fatura['toplam_tutar']:,.2f} ₺</span>
                </div>
            </div>

            <div style="font-size: 12px; color: #64748b; font-style: italic;">
                * İrsaliye yerine geçer. Ödeme Durumu: <strong>{fatura.get('durum', 'Beklemede')}</strong>
            </div>

            <div class="stamp-area">
                <div class="stamp-box">Düzenleyen Kaşe / İmza</div>
                <div class="stamp-box">Teslim Alan Kaşe / İmza</div>
            </div>
        </div>
    </body>
    </html>
    """

def send_invoice_email(alici_musteri_email, sirket_unvani, fatura_bilgisi):
    email_html = f"""
    <div style="font-family: Arial, sans-serif; max-width: 600px; margin: auto; padding: 20px; border: 1px solid #e0e0e0; border-radius: 8px;">
        <h2 style="color: #2c3e50; border-bottom: 2px solid #3498db; padding-bottom: 8px;">E-Fatura Bilgilendirmesi</h2>
        <p>Sayın <strong>{fatura_bilgisi['musteri_unvani']}</strong>,</p>
        <p><strong>{sirket_unvani}</strong> tarafından adınıza düzenlenen faturanın dökümü aşağıdadır:</p>
        <table style="width: 100%; border-collapse: collapse; margin-top: 15px;">
            <tr style="background-color: #f8f9fa;">
                <td style="padding: 8px; border: 1px solid #dee2e6;"><strong>Fatura No:</strong></td>
                <td style="padding: 8px; border: 1px solid #dee2e6;">{fatura_bilgisi['fatura_no']}</td>
            </tr>
            <tr>
                <td style="padding: 8px; border: 1px solid #dee2e6;"><strong>Düzenleyen Firma:</strong></td>
                <td style="padding: 8px; border: 1px solid #dee2e6;">{sirket_unvani}</td>
            </tr>
            <tr style="background-color: #f8f9fa;">
                <td style="padding: 8px; border: 1px solid #dee2e6;"><strong>Fatura Tarihi / Vade:</strong></td>
                <td style="padding: 8px; border: 1px solid #dee2e6;">{fatura_bilgisi['fatura_tarihi']} / {fatura_bilgisi['vade_tarihi']}</td>
            </tr>
            <tr>
                <td style="padding: 8px; border: 1px solid #dee2e6;"><strong>Hizmet / Ürün:</strong></td>
                <td style="padding: 8px; border: 1px solid #dee2e6;">{fatura_bilgisi['urun_hizmet']} ({fatura_bilgisi['miktar']} Adet)</td>
            </tr>
            <tr style="background-color: #f8f9fa;">
                <td style="padding: 8px; border: 1px solid #dee2e6;"><strong>KDV Hariç Tutar:</strong></td>
                <td style="padding: 8px; border: 1px solid #dee2e6;">{fatura_bilgisi['matrah']:,.2f} ₺</td>
            </tr>
            <tr>
                <td style="padding: 8px; border: 1px solid #dee2e6;"><strong>KDV Tutarı (%{fatura_bilgisi['kdv_orani']}):</strong></td>
                <td style="padding: 8px; border: 1px solid #dee2e6;">{fatura_bilgisi['kdv_tutari']:,.2f} ₺</td>
            </tr>
            <tr style="background-color: #e8f4fd;">
                <td style="padding: 10px; border: 1px solid #dee2e6; font-size: 15px;"><strong>ÖDENECEK TOPLAM:</strong></td>
                <td style="padding: 10px; border: 1px solid #dee2e6; font-size: 15px; color: #2980b9; font-weight: bold;">{fatura_bilgisi['toplam_tutar']:,.2f} ₺</td>
            </tr>
        </table>
        <p style="margin-top: 15px; font-size: 12px; color: #7f8c8d;">
            Bu e-posta {sirket_unvani} tarafından müşterimiz olan <strong>{alici_musteri_email}</strong> adresine iletilmiştir.
        </p>
    </div>
    """
    
    if BOT_PASSWORD and BOT_PASSWORD.strip() and BOT_PASSWORD != "abcd efgh ijkl mnop":
        try:
            msg = MIMEMultipart("alternative")
            msg["Subject"] = f"E-Fatura: {fatura_bilgisi['fatura_no']} - {sirket_unvani}"
            msg["From"] = f"{sirket_unvani} <{BOT_EMAIL}>"
            msg["To"] = alici_musteri_email
            msg.attach(MIMEText(email_html, "html", "utf-8"))
            
            with smtplib.SMTP(BOT_SMTP_SERVER, BOT_SMTP_PORT, timeout=12) as server:
                server.starttls()
                server.login(BOT_EMAIL.strip(), BOT_PASSWORD.strip())
                server.send_message(msg)
            return True, email_html, None
        except Exception as e:
            return False, email_html, str(e)
    else:
        return False, email_html, "Kodun başındaki BOT_EMAIL ve BOT_PASSWORD alanına bot Gmail bilgileri henüz girilmedi."

if "authenticated" not in st.session_state:
    st.session_state["authenticated"] = False
    st.session_state["user"] = None

if not st.session_state["authenticated"]:
    st.title("💼 Balkır Muhasebe")
    st.subheader("Lütfen Şirket Hesabınıza Giriş Yapın veya Yeni Hesap Açın")
    
    tab_giris, tab_kayit = st.tabs(["🔑 Giriş Yap", "📝 Şirket Hesabı Aç"])
    
    with tab_giris:
        with st.form("giris_formu"):
            giris_email = st.text_input("Şirket E-Posta Adresi", placeholder="ornek@sirket.com")
            giris_sifre = st.text_input("Şifre", type="password")
            if st.form_submit_button("Giriş Yap", use_container_width=True):
                if not giris_email or not giris_sifre:
                    st.error("Lütfen e-posta ve şifrenizi giriniz.")
                else:
                    conn = get_db_connection()
                    cursor = conn.cursor()
                    cursor.execute("SELECT * FROM sirketler WHERE email = ? AND sifre = ?", (giris_email.strip(), giris_sifre))
                    user = cursor.fetchone()
                    conn.close()
                    if user:
                        st.session_state["authenticated"] = True
                        st.session_state["user"] = dict(user)
                        st.rerun()
                    else:
                        st.error("Hatalı e-posta veya şifre.")

    with tab_kayit:
        with st.form("kayit_formu"):
            col_k1, col_k2 = st.columns(2)
            with col_k1:
                yeni_unvan = st.text_input("Şirket Ticari Unvanı *", placeholder="Örn: Atlas Teknoloji Ltd. Şti.")
                yeni_yetkili = st.text_input("Yetkili Adı Soyadı *", placeholder="Örn: Ahmet Yılmaz")
                yeni_email = st.text_input("Şirket E-Posta Adresi *", placeholder="muhasebe@sirket.com")
                yeni_sifre = st.text_input("Şifre *", type="password")
            with col_k2:
                yeni_vergi_no = st.text_input("Vergi Kimlik Numarası", placeholder="10 Haneli VKN")
                yeni_vergi_dairesi = st.text_input("Vergi Dairesi", placeholder="Örn: Kadıköy")
                yeni_telefon = st.text_input("Telefon Numarası", placeholder="0216 000 00 00")
                yeni_adres = st.text_area("Şirket Adresi", placeholder="Açık adres...")
                
            if st.form_submit_button("Şirket Hesabını Oluştur", use_container_width=True):
                if not yeni_unvan.strip() or not yeni_email.strip() or not yeni_sifre.strip() or not yeni_yetkili.strip():
                    st.error("Lütfen zorunlu alanları doldurunuz.")
                else:
                    try:
                        conn = get_db_connection()
                        cursor = conn.cursor()
                        cursor.execute("""
                            INSERT INTO sirketler (sirket_unvani, yetkili_adi, email, sifre, vergi_no, vergi_dairesi, telefon, adres, kayit_tarihi, smtp_email)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """, (
                            yeni_unvan.strip(), yeni_yetkili.strip(), yeni_email.strip(), yeni_sifre.strip(),
                            yeni_vergi_no.strip(), yeni_vergi_dairesi.strip(), yeni_telefon.strip(),
                            yeni_adres.strip(), str(date.today()), BOT_EMAIL
                        ))
                        conn.commit()
                        new_id = cursor.lastrowid
                        cursor.execute("SELECT * FROM sirketler WHERE id = ?", (new_id,))
                        user = cursor.fetchone()
                        conn.close()
                        st.session_state["authenticated"] = True
                        st.session_state["user"] = dict(user)
                        st.rerun()
                    except sqlite3.IntegrityError:
                        st.error("Bu e-posta adresiyle kayıtlı bir şirket bulunmaktadır.")
                    except Exception as e:
                        st.error(f"Kayıt hatası: {e}")
    st.stop()

current_user = st.session_state["user"]
sirket_id = current_user["id"]
sirket_unvani = current_user["sirket_unvani"]
sirket_email = current_user["email"]

conn = get_db_connection()
cursor = conn.cursor()
cursor.execute("SELECT * FROM sirketler WHERE id = ?", (sirket_id,))
current_user = dict(cursor.fetchone())
conn.close()
st.session_state["user"] = current_user

with st.sidebar:
    st.title("💼 Muhasebe Portalı")
    st.markdown(f"🏢 **{sirket_unvani}**")
    st.caption(f"📧 {sirket_email}")
    st.caption(f"👤 {current_user['yetkili_adi']}")
    
    if st.button("🚪 Çıkış Yap", use_container_width=True):
        st.session_state["authenticated"] = False
        st.session_state["user"] = None
        st.rerun()
        
    st.markdown("---")
    
    
    menu = st.radio(
        "Menü",
        [
            "📊 Genel Bakış",
            "📝 Yeni Fatura Kes",
            "📋 Fatura Takip ve Listesi",
            "📦 Stok Yönetimi",
            "📈 Finansal Analiz",
            "👥 Müşteri Yönetimi"
        ],
        index=0
    )
    st.markdown("---")
    df_all = get_invoices_df(sirket_id)
    musteriler_df = get_customers_df(sirket_id)
    stoklar_df = get_stocks_df(sirket_id)
    st.write(f"**Kayıtlı Müşteri:** {len(musteriler_df)}")
    st.write(f"**Kayıtlı Stok Kalemi:** {len(stoklar_df)}")
    st.write(f"**Toplam Fatura:** {len(df_all)}")
    if not df_all.empty:
        toplam_ciro = df_all[df_all['fatura_turu'] == 'Satış']['toplam_tutar'].sum()
        st.write(f"**Toplam Satış:** {toplam_ciro:,.2f} ₺")

if menu == "📊 Genel Bakış":
    st.title("📊 Muhasebe ve Finansal Gösterge Paneli")
    df = get_invoices_df(sirket_id)
    
    if df.empty:
        st.info("Henüz kayıtlı fatura bulunmamaktadır. İşlem yapmak için önce Müşteri Yönetimi ve Stok Yönetimi sayfalarından kayıt yapabilir, ardından Yeni Fatura Kes sayfasından fatura oluşturabilirsiniz.")
    else:
        satis_df = df[df['fatura_turu'] == 'Satış']
        alis_df = df[df['fatura_turu'] == 'Alış']
        
        toplam_satis = satis_df['toplam_tutar'].sum() if not satis_df.empty else 0.0
        toplam_alis = alis_df['toplam_tutar'].sum() if not alis_df.empty else 0.0
        net_kar = toplam_satis - toplam_alis
        
        tahsil_edilen = satis_df[satis_df['durum'] == 'Ödendi']['toplam_tutar'].sum() if not satis_df.empty else 0.0
        bekleyen_alacak = satis_df[satis_df['durum'].isin(['Beklemede', 'Gecikmiş'])]['toplam_tutar'].sum() if not satis_df.empty else 0.0
        
        col1, col2, col3, col4 = st.columns(4)
        with col1:
            st.metric("Toplam Satış Cirosu", f"{toplam_satis:,.2f} ₺", delta=f"{len(satis_df)} Adet Satış")
        with col2:
            st.metric("Tahsil Edilen Tutar", f"{tahsil_edilen:,.2f} ₺")
        with col3:
            st.metric("Bekleyen Alacak", f"{bekleyen_alacak:,.2f} ₺", delta_color="inverse")
        with col4:
            st.metric("Net Bakiye", f"{net_kar:,.2f} ₺", delta=f"Gider: {toplam_alis:,.2f} ₺")
        
        st.markdown("---")
        col_g1, col_g2 = st.columns(2)
        with col_g1:
            st.subheader("Fatura Durum Dağılımı")
            fig, ax = plt.subplots(figsize=(6, 4), dpi=120)
            durum_counts = df['durum'].value_counts()
            renkler = {'Ödendi': '#2ecc71', 'Beklemede': '#f39c12', 'Gecikmiş': '#e74c3c', 'İptal': '#95a5a6'}
            bar_colors = [renkler.get(x, '#3498db') for x in durum_counts.index]
            wedges, texts, autotexts = ax.pie(
                durum_counts,
                labels=durum_counts.index,
                autopct='%1.1f%%',
                startangle=140,
                colors=bar_colors,
                pctdistance=0.8,
                wedgeprops=dict(width=0.4, edgecolor='white', linewidth=2)
            )
            for autotext in autotexts:
                autotext.set_color('white')
                autotext.set_weight('bold')
            ax.set_title("Fatura Statüleri Dağılımı", fontsize=11, fontweight='bold', pad=10)
            plt.tight_layout()
            st.pyplot(fig)
            plt.close()
            
        with col_g2:
            st.subheader("Satış ve Alış Karşılaştırması")
            fig, ax = plt.subplots(figsize=(6, 4), dpi=120)
            tur_ozet = df.groupby('fatura_turu')['toplam_tutar'].sum().reset_index()
            sns.barplot(data=tur_ozet, x='fatura_turu', y='toplam_tutar', palette={'Satış': '#27ae60', 'Alış': '#c0392b'}, ax=ax, edgecolor='black', alpha=0.85)
            ax.set_ylabel("Toplam Tutar (₺)", fontsize=10, fontweight='bold')
            ax.set_xlabel("Fatura Türü", fontsize=10, fontweight='bold')
            ax.set_title("Toplam İşlem Hacmi", fontsize=11, fontweight='bold', pad=10)
            for p in ax.patches:
                height = p.get_height()
                ax.annotate(f'{height:,.0f} ₺',
                            (p.get_x() + p.get_width() / 2., height / 2),
                            ha='center', va='center', xytext=(0, 0),
                            textcoords='offset points', color='white', fontweight='bold', fontsize=11)
            plt.tight_layout()
            st.pyplot(fig)
            plt.close()

        st.subheader("Son Düzenlenen Faturalar")
        gosterim_df = df.copy()
        gosterim_df['fatura_tarihi'] = gosterim_df['fatura_tarihi'].dt.strftime('%d.%m.%Y')
        gosterim_df['vade_tarihi'] = gosterim_df['vade_tarihi'].dt.strftime('%d.%m.%Y')
        gosterim_df['toplam_tutar'] = gosterim_df['toplam_tutar'].apply(lambda x: f"{x:,.2f} ₺")
        gosterim_df = gosterim_df.rename(columns={
            'fatura_no': 'Fatura No',
            'fatura_turu': 'Fatura Türü',
            'musteri_unvani': 'Müşteri Unvanı',
            'fatura_tarihi': 'Fatura Tarihi',
            'vade_tarihi': 'Vade Tarihi',
            'toplam_tutar': 'Toplam Tutar',
            'durum': 'Durum'
        })
        st.dataframe(
            gosterim_df[['Fatura No', 'Fatura Türü', 'Müşteri Unvanı', 'Fatura Tarihi', 'Vade Tarihi', 'Toplam Tutar', 'Durum']].head(5),
            use_container_width=True,
            hide_index=True
        )

elif menu == "📦 Stok Yönetimi":
    st.title("📦 Ürün ve Stok Yönetimi")
    tab_stk_list, tab_stk_ekle, tab_stk_arttir = st.tabs(["📋 Stok Listesi", "➕ Yeni Stok / Ürün Aç", "🔄 Stok Girişi Yap"])
    
    with tab_stk_list:
        stoklar = get_stocks_df(sirket_id)
        if stoklar.empty:
            st.info("Henüz sisteme kayıtlı stok kalemi bulunmamaktadır. 'Yeni Stok / Ürün Aç' sekmesinden ilk ürününüzü kaydedebilirsiniz.")
        else:
            goster_stok = stoklar.copy()
            goster_stok['satis_fiyati'] = goster_stok['satis_fiyati'].apply(lambda x: f"{x:,.2f} ₺")
            goster_stok['kdv_orani'] = goster_stok['kdv_orani'].apply(lambda x: f"%{x}")
            goster_stok = goster_stok.rename(columns={
                'urun_kodu': 'Ürün Kodu',
                'urun_adi': 'Ürün / Hizmet Adı',
                'kategori': 'Kategori',
                'birim': 'Birim',
                'stok_miktari': 'Mevcut Stok',
                'satis_fiyati': 'Satış Fiyatı',
                'kdv_orani': 'KDV Oranı',
                'aciklama': 'Açıklama'
            })
            st.dataframe(
                goster_stok[['Ürün Kodu', 'Ürün / Hizmet Adı', 'Kategori', 'Birim', 'Mevcut Stok', 'Satış Fiyatı', 'KDV Oranı', 'Açıklama']],
                use_container_width=True,
                hide_index=True
            )

    with tab_stk_ekle:
        st.subheader("Yeni Stok / Ürün Kartı Aç")
        stk_kodu_otomatik = generate_stock_code(sirket_id)
        with st.form("yeni_stok_formu", clear_on_submit=True):
            col_s1, col_s2, col_s3 = st.columns(3)
            with col_s1:
                yeni_stk_ad = st.text_input("Ürün / Hizmet Adı *", placeholder="Örn: Laptop Bilgisayar")
                yeni_stk_kod = st.text_input("Stok Kodu", value=stk_kodu_otomatik)
            with col_s2:
                yeni_stk_kat = st.selectbox("Kategori", ["Elektronik", "Donanım", "Hizmet / Danışmanlık", "Yazılım", "Ofis Malzemesi", "Diğer"])
                yeni_stk_birim = st.selectbox("Birim", ["Adet", "Paket", "Saat", "Ay", "Hizmet", "Kg", "Metre"])
            with col_s3:
                yeni_stk_miktar = st.number_input("Başlangıç Stok Miktarı", min_value=0.0, value=10.0, step=1.0)
                yeni_stk_fiyat = st.number_input("Birim Satış Fiyatı (₺ KDV Hariç) *", min_value=0.0, value=1000.0, step=100.0)
            
            col_s4, col_s5 = st.columns([1, 3])
            with col_s4:
                yeni_stk_kdv = st.selectbox("KDV Oranı (%)", [20, 10, 1], index=0)
            with col_s5:
                yeni_stk_aciklama = st.text_input("Ürün Açıklaması / Model", placeholder="Örn: 16GB RAM i7 İşlemci")
                
            if st.form_submit_button("Ürünü / Stoğu Kaydet", use_container_width=True):
                if not yeni_stk_ad.strip():
                    st.error("Lütfen ürün adını giriniz.")
                else:
                    conn = get_db_connection()
                    cursor = conn.cursor()
                    cursor.execute("""
                        INSERT INTO stoklar (sirket_id, urun_kodu, urun_adi, kategori, birim, stok_miktari, satis_fiyati, kdv_orani, aciklama, kayit_tarihi)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        sirket_id, yeni_stk_kod.strip(), yeni_stk_ad.strip(), yeni_stk_kat, yeni_stk_birim,
                        yeni_stk_miktar, yeni_stk_fiyat, yeni_stk_kdv, yeni_stk_aciklama.strip(), str(date.today())
                    ))
                    conn.commit()
                    conn.close()
                    st.success(f"'{yeni_stk_ad}' ürünü {yeni_stk_miktar} {yeni_stk_birim} stokla kaydedildi.")
                    st.rerun()

    with tab_stk_arttir:
        st.subheader("Var Olan Ürüne Stok Girişi Yap")
        stoklar_mevcut = get_stocks_df(sirket_id)
        if stoklar_mevcut.empty:
            st.info("Henüz stok kaydı bulunmuyor.")
        else:
            secenekler = {f"{row['urun_kodu']} - {row['urun_adi']} (Mevcut: {row['stok_miktari']} {row['birim']})": row['id'] for _, row in stoklar_mevcut.iterrows()}
            secilen_etiket = st.selectbox("Stok Eklenecek Ürün:", options=list(secenekler.keys()))
            eklenecek_adet = st.number_input("Eklenecek Miktar", min_value=1.0, value=5.0, step=1.0)
            if st.button("Stok Miktarını Güncelle"):
                stk_secili_id = secenekler[secilen_etiket]
                conn = get_db_connection()
                conn.execute("UPDATE stoklar SET stok_miktari = stok_miktari + ? WHERE id = ? AND sirket_id = ?", (eklenecek_adet, stk_secili_id, sirket_id))
                conn.commit()
                conn.close()
                st.success("Stok miktarı başarıyla artırıldı.")
                st.rerun()

elif menu == "📝 Yeni Fatura Kes":
    st.title("📝 Yeni Fatura Oluşturma")
    musteriler_df = get_customers_df(sirket_id)
    stoklar_df = get_stocks_df(sirket_id)
    
    if musteriler_df.empty:
        st.warning("Fatura kesebilmek için önce en az bir müşteri eklemeniz gerekmektedir.")
        st.info("Lütfen Müşteri Yönetimi sayfasına giderek müşterinizin adını ve adresini giriniz.")
    else:
        yeni_fatura_no = generate_invoice_number(sirket_id)
        with st.form("yeni_fatura_formu", clear_on_submit=False):
            col_b1, col_b2, col_b3 = st.columns(3)
            with col_b1:
                fatura_no = st.text_input("Fatura Numarası", value=yeni_fatura_no)
            with col_b2:
                fatura_turu = st.selectbox("Fatura Türü", ["Satış", "Alış"], index=0)
            with col_b3:
                musteri_secimi = st.selectbox("Müşteri Seçimi *", musteriler_df['unvan'].tolist())
            
            secilen_musteri_row = musteriler_df[musteriler_df['unvan'] == musteri_secimi].iloc[0]
            musteri_kayitli_email = secilen_musteri_row['email'] or ""
            st.caption(f"📍 **Adres:** {secilen_musteri_row['adres']} | 📧 **Müşteri Maili:** {musteri_kayitli_email or 'Kayıtlı mail yok'}")
            
            col_t1, col_t2 = st.columns(2)
            with col_t1:
                fatura_tarihi = st.date_input("Fatura Tarihi", value=date.today())
            with col_t2:
                vade_tarihi = st.date_input("Vade Tarihi", value=date.today() + timedelta(days=30))
            
            st.markdown("##### 📦 Ürün ve Kalem Seçimi")
            
            secilen_stok_id = None
            varsayilan_ad = ""
            varsayilan_fiyat = 1000.0
            varsayilan_kdv_idx = 0
            
            if not stoklar_df.empty:
                stok_secim_listesi = ["(Manuel Serbest Ürün Girişi)"] + [f"{r['urun_kodu']} | {r['urun_adi']} (Stok: {r['stok_miktari']} {r['birim']}) - {r['satis_fiyati']:,.2f} ₺" for _, r in stoklar_df.iterrows()]
                stok_tercihi = st.selectbox("Kayıtlı Stoktan Ürün Seçimi:", stok_secim_listesi)
                if stok_tercihi != "(Manuel Serbest Ürün Girişi)":
                    stok_kod_parca = stok_tercihi.split(" | ")[0]
                    stk_row = stoklar_df[stoklar_df['urun_kodu'] == stok_kod_parca].iloc[0]
                    secilen_stok_id = int(stk_row['id'])
                    varsayilan_ad = stk_row['urun_adi']
                    varsayilan_fiyat = float(stk_row['satis_fiyati'])
                    if stk_row['kdv_orani'] == 20:
                        varsayilan_kdv_idx = 0
                    elif stk_row['kdv_orani'] == 10:
                        varsayilan_kdv_idx = 1
                    else:
                        varsayilan_kdv_idx = 2
            
            col_k1, col_k2, col_k3, col_k4 = st.columns([3, 1, 1.5, 1.5])
            with col_k1:
                urun_hizmet = st.text_input("Ürün / Hizmet Açıklaması *", value=varsayilan_ad, placeholder="Örn: Laptop Bilgisayar")
            with col_k2:
                miktar = st.number_input("Miktar / Adet", min_value=1.0, value=1.0, step=1.0)
            with col_k3:
                birim_fiyat = st.number_input("Birim Fiyat (₺ KDV Hariç)", min_value=0.0, value=varsayilan_fiyat, step=100.0)
            with col_k4:
                kdv_orani = st.selectbox("KDV Oranı (%)", [20, 10, 1], index=varsayilan_kdv_idx)
            
            matrah = miktar * birim_fiyat
            kdv_tutari = matrah * (kdv_orani / 100.0)
            toplam_tutar = matrah + kdv_tutari
            
            st.info(f"💡 **Matrah:** {matrah:,.2f} ₺ | **KDV Tutarı (%{kdv_orani}):** {kdv_tutari:,.2f} ₺ | **Genel Toplam:** {toplam_tutar:,.2f} ₺")
            
            col_d1, col_d2 = st.columns(2)
            with col_d1:
                durum = st.selectbox("Ödeme Durumu", ["Ödendi", "Beklemede", "Gecikmiş", "İptal"], index=1)
            with col_d2:
                aciklama = st.text_input("Açıklama", placeholder="Ek notlar...")
            
            col_m1, col_m2 = st.columns([1, 2])
            with col_m1:
                epostaya_gonder = st.checkbox("Faturayı müşterinin e-posta adresine gönder", value=True)
            with col_m2:
                hedef_musteri_email = st.text_input("Müşteri E-Posta Adresi:", value=musteri_kayitli_email, placeholder="musteri@mail.com")
            
            if st.form_submit_button("💾 Faturayı Kaydet ve Belge Oluştur", use_container_width=True):
                if not urun_hizmet.strip():
                    st.error("Lütfen ürün veya hizmet açıklamasını giriniz.")
                else:
                    musteri_id = int(secilen_musteri_row['id'])
                    musteri_adresi = str(secilen_musteri_row['adres'])
                    try:
                        conn = get_db_connection()
                        cursor = conn.cursor()
                        cursor.execute("""
                            INSERT INTO faturalar (
                                sirket_id, stok_id, fatura_no, fatura_turu, musteri_id, musteri_unvani, musteri_adresi, musteri_email,
                                fatura_tarihi, vade_tarihi, urun_hizmet, miktar, birim_fiyat, kdv_orani,
                                matrah, kdv_tutari, toplam_tutar, durum, aciklama
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """, (
                            sirket_id, secilen_stok_id, fatura_no, fatura_turu, musteri_id, musteri_secimi, musteri_adresi, hedef_musteri_email.strip(),
                            str(fatura_tarihi), str(vade_tarihi), urun_hizmet, miktar, birim_fiyat, kdv_orani,
                            matrah, kdv_tutari, toplam_tutar, durum, aciklama
                        ))
                        
                        if secilen_stok_id:
                            if fatura_turu == "Satış":
                                cursor.execute("UPDATE stoklar SET stok_miktari = stok_miktari - ? WHERE id = ?", (miktar, secilen_stok_id))
                            else:
                                cursor.execute("UPDATE stoklar SET stok_miktari = stok_miktari + ? WHERE id = ?", (miktar, secilen_stok_id))
                                
                        conn.commit()
                        conn.close()
                        
                        st.success(f"✅ {fatura_no} numaralı fatura kaydedildi. Toplam Tutar: {toplam_tutar:,.2f} ₺")
                        if secilen_stok_id and fatura_turu == "Satış":
                            st.info(f"📦 '{urun_hizmet}' stoğundan {miktar} adet düşüldü.")
                        elif secilen_stok_id and fatura_turu == "Alış":
                            st.info(f"📦 '{urun_hizmet}' stoğuna {miktar} adet eklendi.")
                        
                        f_data = {
                            'fatura_no': fatura_no,
                            'fatura_turu': fatura_turu,
                            'musteri_unvani': musteri_secimi,
                            'musteri_adresi': musteri_adresi,
                            'musteri_email': hedef_musteri_email.strip(),
                            'fatura_tarihi': fatura_tarihi.strftime('%d.%m.%Y'),
                            'vade_tarihi': vade_tarihi.strftime('%d.%m.%Y'),
                            'urun_hizmet': urun_hizmet,
                            'miktar': miktar,
                            'birim_fiyat': birim_fiyat,
                            'matrah': matrah,
                            'kdv_orani': kdv_orani,
                            'kdv_tutari': kdv_tutari,
                            'toplam_tutar': toplam_tutar,
                            'durum': durum
                        }
                        
                        if epostaya_gonder:
                            if not hedef_musteri_email.strip():
                                st.warning("⚠️ Müşteri e-posta adresi girilmediği için mail gönderilemedi.")
                            else:
                                gonderildi, email_html, err = send_invoice_email(hedef_musteri_email.strip(), sirket_unvani, f_data)
                                if gonderildi:
                                    st.success(f"📧 Fatura belgesi müşterinin {hedef_musteri_email} adresine iletildi.")
                                else:
                                    st.warning(f"⚠️ E-posta ulaştırılamadı: {err}")
                                    
                        st.markdown("---")
                        st.subheader("📄 Resmi E-Arşiv Fatura Belgesi")
                        st.caption("Faturayı doğrudan yazdırabilir veya PDF olarak bilgisayarınıza kaydedebilirsiniz:")
                        fatura_html = generate_printable_invoice_html(current_user, f_data)
                        st.components.v1.html(fatura_html, height=750, scrolling=True)
                    except sqlite3.IntegrityError:
                        st.error("Bu fatura numarası zaten kayıtlı.")
                    except Exception as e:
                        st.error(f"Kayıt hatası: {e}")

elif menu == "📋 Fatura Takip ve Listesi":
    st.title("📋 Fatura Takip ve Listesi")
    df = get_invoices_df(sirket_id)
    
    if df.empty:
        st.info("Kayıtlı fatura bulunmamaktadır.")
    else:
        col_f1, col_f2, col_f3 = st.columns(3)
        with col_f1:
            tur_sec = st.multiselect("Fatura Türü", options=df['fatura_turu'].unique(), default=df['fatura_turu'].unique())
        with col_f2:
            durum_sec = st.multiselect("Ödeme Durumu", options=df['durum'].unique(), default=df['durum'].unique())
        with col_f3:
            musteri_list = ["Tümü"] + sorted(df['musteri_unvani'].unique().tolist())
            musteri_sec = st.selectbox("Müşteri", options=musteri_list)
            
        filtreli = df[(df['fatura_turu'].isin(tur_sec)) & (df['durum'].isin(durum_sec))]
        if musteri_sec != "Tümü":
            filtreli = filtreli[filtreli['musteri_unvani'] == musteri_sec]
            
        st.write(f"**Toplam Bulunan Fatura:** {len(filtreli)}")
        
        goster_df = filtreli.copy()
        goster_df['fatura_tarihi'] = goster_df['fatura_tarihi'].dt.strftime('%d.%m.%Y')
        goster_df['vade_tarihi'] = goster_df['vade_tarihi'].dt.strftime('%d.%m.%Y')
        goster_df['toplam_tutar'] = goster_df['toplam_tutar'].apply(lambda x: f"{x:,.2f} ₺")
        goster_df = goster_df.rename(columns={
            'fatura_no': 'Fatura No',
            'fatura_turu': 'Fatura Türü',
            'musteri_unvani': 'Müşteri Unvanı',
            'musteri_adresi': 'Müşteri Adresi',
            'musteri_email': 'Müşteri E-Postası',
            'fatura_tarihi': 'Fatura Tarihi',
            'vade_tarihi': 'Vade Tarihi',
            'urun_hizmet': 'Ürün / Hizmet',
            'toplam_tutar': 'Toplam Tutar',
            'durum': 'Durum'
        })
        
        tablo_kolonlari = ['Fatura No', 'Fatura Türü', 'Müşteri Unvanı', 'Müşteri Adresi', 'Müşteri E-Postası', 'Fatura Tarihi', 'Vade Tarihi', 'Ürün / Hizmet', 'Toplam Tutar', 'Durum']
        tablo_df = goster_df[tablo_kolonlari]
        st.dataframe(tablo_df, use_container_width=True, hide_index=True)
        
        col_down1, col_down2 = st.columns(2)
        with col_down1:
            excel_buffer = io.BytesIO()
            with pd.ExcelWriter(excel_buffer, engine='openpyxl') as writer:
                tablo_df.to_excel(writer, index=False, sheet_name='Faturalar')
            st.download_button(
                label="📊 Doğrudan Excel (.xlsx) Olarak İndir",
                data=excel_buffer.getvalue(),
                file_name="fatura_listesi.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True
            )
            
        with col_down2:
            csv_bytes = tablo_df.to_csv(sep=';', index=False, encoding='utf-8-sig').encode('utf-8-sig')
            st.download_button(
                label="📥 Excel Uyumlu CSV (.csv) Olarak İndir",
                data=csv_bytes,
                file_name="fatura_listesi.csv",
                mime="text/csv",
                use_container_width=True
            )
        
        st.markdown("---")
        st.subheader("Fatura İşlemleri ve Belge Çıktısı")
        col_i1, col_i2, col_i3 = st.columns(3)
        with col_i1:
            st.markdown("##### Durum Güncelle")
            secili_fatura = st.selectbox("Fatura Seçiniz:", options=df['fatura_no'].tolist(), key="islem_fatura")
            yeni_statü = st.selectbox("Yeni Durum:", ["Ödendi", "Beklemede", "Gecikmiş", "İptal"])
            if st.button("Durumu Kaydet"):
                conn = get_db_connection()
                conn.execute("UPDATE faturalar SET durum = ? WHERE fatura_no = ? AND sirket_id = ?", (yeni_statü, secili_fatura, sirket_id))
                conn.commit()
                conn.close()
                st.success(f"{secili_fatura} durumu '{yeni_statü}' olarak güncellendi.")
                st.rerun()
                
        with col_i2:
            st.markdown("##### Müşteriye E-Posta Gönder")
            secili_fatura_mail = st.selectbox("Gönderilecek Fatura:", options=df['fatura_no'].tolist(), key="mail_fatura")
            fat_row_mail = df[df['fatura_no'] == secili_fatura_mail].iloc[0]
            hedef_m_mail = st.text_input("Gönderilecek E-Posta:", value=fat_row_mail['musteri_email'] or "")
            if st.button("Müşteriye E-Posta İlet"):
                if not hedef_m_mail.strip():
                    st.error("Lütfen bir e-posta adresi giriniz.")
                else:
                    f_data = {
                        'fatura_no': fat_row_mail['fatura_no'],
                        'fatura_turu': fat_row_mail['fatura_turu'],
                        'musteri_unvani': fat_row_mail['musteri_unvani'],
                        'musteri_adresi': fat_row_mail.get('musteri_adresi', '-'),
                        'musteri_email': hedef_m_mail.strip(),
                        'fatura_tarihi': fat_row_mail['fatura_tarihi'].strftime('%d.%m.%Y'),
                        'vade_tarihi': fat_row_mail['vade_tarihi'].strftime('%d.%m.%Y'),
                        'urun_hizmet': fat_row_mail['urun_hizmet'],
                        'miktar': fat_row_mail['miktar'],
                        'birim_fiyat': fat_row_mail['birim_fiyat'],
                        'matrah': fat_row_mail['matrah'],
                        'kdv_orani': fat_row_mail['kdv_orani'],
                        'kdv_tutari': fat_row_mail['kdv_tutari'],
                        'toplam_tutar': fat_row_mail['toplam_tutar'],
                        'durum': fat_row_mail['durum']
                    }
                    gonderildi, m_html, err = send_invoice_email(hedef_m_mail.strip(), sirket_unvani, f_data)
                    if gonderildi:
                        st.success(f"✅ {secili_fatura_mail} numaralı fatura {hedef_m_mail} adresine iletildi.")
                    else:
                        st.warning(f"⚠️ E-posta ulaştırılamadı: {err}")

        with col_i3:
            st.markdown("##### 🖨️ Faturayı Görüntüle & Yazdır")
            secili_fatura_yazdir = st.selectbox("Yazdırılacak Fatura:", options=df['fatura_no'].tolist(), key="yazdir_fatura")
            goster_btn = st.button("Fatura Belgesini Aç")

        if 'secili_fatura_yazdir' in locals() and secili_fatura_yazdir:
            fat_secili_row = df[df['fatura_no'] == secili_fatura_yazdir].iloc[0]
            f_yazdir_data = {
                'fatura_no': fat_secili_row['fatura_no'],
                'fatura_turu': fat_secili_row['fatura_turu'],
                'musteri_unvani': fat_secili_row['musteri_unvani'],
                'musteri_adresi': fat_secili_row.get('musteri_adresi', '-'),
                'musteri_email': fat_secili_row.get('musteri_email', '-'),
                'fatura_tarihi': fat_secili_row['fatura_tarihi'].strftime('%d.%m.%Y'),
                'vade_tarihi': fat_secili_row['vade_tarihi'].strftime('%d.%m.%Y'),
                'urun_hizmet': fat_secili_row['urun_hizmet'],
                'miktar': fat_secili_row['miktar'],
                'birim_fiyat': fat_secili_row['birim_fiyat'],
                'matrah': fat_secili_row['matrah'],
                'kdv_orani': fat_secili_row['kdv_orani'],
                'kdv_tutari': fat_secili_row['kdv_tutari'],
                'toplam_tutar': fat_secili_row['toplam_tutar'],
                'durum': fat_secili_row['durum']
            }
            st.markdown("---")
            st.subheader(f"📄 {secili_fatura_yazdir} - Resmi E-Arşiv Fatura Çıktısı")
            yazdir_html = generate_printable_invoice_html(current_user, f_yazdir_data)
            st.components.v1.html(yazdir_html, height=750, scrolling=True)

elif menu == "📈 Finansal Analiz":
    st.title("📈 Finansal Analiz ve Grafikler")
    df = get_invoices_df(sirket_id)
    
    if df.empty:
        st.info("Finansal grafiklerin görüntülenebilmesi için en az bir fatura kaydetmeniz gerekmektedir.")
    else:
        satislar = df[df['fatura_turu'] == 'Satış'].copy()
        st.subheader("1. Aylık Ciro ve Satış Trendi")
        if not satislar.empty:
            satislar['Yil_Ay'] = satislar['fatura_tarihi'].dt.to_period('M').astype(str)
            aylik_ciro = satislar.groupby('Yil_Ay')['toplam_tutar'].sum().reset_index()
            fig1, ax1 = plt.subplots(figsize=(10, 4.5), dpi=130)
            sns.lineplot(
                data=aylik_ciro,
                x='Yil_Ay',
                y='toplam_tutar',
                marker='o',
                markersize=9,
                linewidth=2.5,
                color='#2980b9',
                ax=ax1
            )
            ax1.fill_between(range(len(aylik_ciro)), aylik_ciro['toplam_tutar'], color='#2980b9', alpha=0.15)
            for idx, row in aylik_ciro.iterrows():
                ax1.annotate(
                    f"{row['toplam_tutar']:,.0f} ₺",
                    (idx, row['toplam_tutar']),
                    textcoords="offset points",
                    xytext=(0, 10),
                    ha='center',
                    fontweight='bold',
                    fontsize=9,
                    color='#2c3e50'
                )
            ax1.set_title("Aylık Satış Trendi (₺)", fontsize=12, fontweight='bold', pad=12)
            ax1.set_xlabel("Dönem", fontsize=10, fontweight='bold')
            ax1.set_ylabel("Hasılat (₺)", fontsize=10, fontweight='bold')
            ax1.grid(True, linestyle='--', alpha=0.6)
            plt.xticks(rotation=25)
            plt.tight_layout()
            st.pyplot(fig1)
            plt.close()
        else:
            st.write("Henüz satış faturası bulunmamaktadır.")

        st.markdown("---")
        col_a1, col_a2 = st.columns(2)
        with col_a1:
            st.subheader("2. Müşteri Bazlı Satış Yoğunluğu")
            if not satislar.empty:
                m_ciro = satislar.groupby('musteri_unvani')['toplam_tutar'].sum().reset_index().sort_values(by='toplam_tutar', ascending=False).head(5)
                fig2, ax2 = plt.subplots(figsize=(7, 4.5), dpi=120)
                sns.barplot(data=m_ciro, y='musteri_unvani', x='toplam_tutar', palette='viridis', ax=ax2, edgecolor='black', alpha=0.9)
                ax2.set_title("En Yüksek Hasılat Sağlanan Müşteriler", fontsize=11, fontweight='bold', pad=10)
                ax2.set_xlabel("Toplam Tutar (₺)", fontsize=9, fontweight='bold')
                ax2.set_ylabel("", fontsize=9)
                for p in ax2.patches:
                    width = p.get_width()
                    ax2.annotate(f" {width:,.0f} ₺",
                                 (width, p.get_y() + p.get_height() / 2.),
                                 ha='left', va='center', fontsize=9, fontweight='bold', color='#1a252f')
                plt.tight_layout()
                st.pyplot(fig2)
                plt.close()
            else:
                st.write("Veri bulunmamaktadır.")

        with col_a2:
            st.subheader("3. KDV Dilimlerine Göre Hacim")
            kdv_df = df.groupby('kdv_orani')['matrah'].sum().reset_index()
            kdv_df['etiket'] = kdv_df['kdv_orani'].apply(lambda x: f"%{x} KDV")
            fig3, ax3 = plt.subplots(figsize=(7, 4.5), dpi=120)
            sns.barplot(data=kdv_df, x='etiket', y='matrah', palette='coolwarm', ax=ax3, edgecolor='black', alpha=0.85)
            ax3.set_title("KDV Dilimleri Dağılımı", fontsize=11, fontweight='bold', pad=10)
            ax3.set_xlabel("KDV Oranı", fontsize=9, fontweight='bold')
            ax3.set_ylabel("KDV Hariç Matrah (₺)", fontsize=9, fontweight='bold')
            for p in ax3.patches:
                height = p.get_height()
                ax3.annotate(f"{height:,.0f} ₺",
                             (p.get_x() + p.get_width() / 2., height / 2),
                             ha='center', va='center', fontsize=10, fontweight='bold', color='white')
            plt.tight_layout()
            st.pyplot(fig3)
            plt.close()

elif menu == "👥 Müşteri Yönetimi":
    st.title("👥 Müşteri Yönetimi")
    tab_m_list, tab_m_ekle = st.tabs(["📋 Müşteri Listesi", "➕ Yeni Müşteri Ekle"])
    
    with tab_m_list:
        musteriler = get_customers_df(sirket_id)
        faturalar = get_invoices_df(sirket_id)
        
        if musteriler.empty:
            st.info("Henüz kayıtlı müşteri bulunmamaktadır. Yeni Müşteri Ekle sekmesinden müşteri ekleyebilirsiniz.")
        else:
            if not faturalar.empty and 'musteri_id' in faturalar.columns:
                satislar = faturalar[faturalar['fatura_turu'] == 'Satış']
                if not satislar.empty:
                    satis_ozet = satislar.groupby('musteri_id')['toplam_tutar'].sum().reset_index()
                    satis_ozet.rename(columns={'toplam_tutar': 'Toplam_Hasılat'}, inplace=True)
                    m_bakiye = pd.merge(musteriler, satis_ozet, left_on='id', right_on='musteri_id', how='left')
                    m_bakiye['Toplam_Hasılat'] = m_bakiye['Toplam_Hasılat'].fillna(0.0)
                else:
                    m_bakiye = musteriler.copy()
                    m_bakiye['Toplam_Hasılat'] = 0.0
            else:
                m_bakiye = musteriler.copy()
                m_bakiye['Toplam_Hasılat'] = 0.0
                
            m_bakiye['Toplam_Hasılat'] = m_bakiye['Toplam_Hasılat'].apply(lambda x: f"{x:,.2f} ₺")
            m_goster = m_bakiye.rename(columns={
                'unvan': 'Müşteri / Firma Adı',
                'adres': 'Adres',
                'telefon': 'Telefon',
                'email': 'E-Posta',
                'Toplam_Hasılat': 'Toplam Satış Hacmi'
            })
            st.dataframe(
                m_goster[['Müşteri / Firma Adı', 'Adres', 'Telefon', 'E-Posta', 'Toplam Satış Hacmi']],
                use_container_width=True,
                hide_index=True
            )
            
    with tab_m_ekle:
        st.subheader("Yeni Müşteri Kaydı")
        with st.form("yeni_musteri_formu", clear_on_submit=True):
            col_u1, col_u2 = st.columns(2)
            with col_u1:
                m_unvan = st.text_input("Müşteri / Firma Adı *", placeholder="Örn: ABC Ltd. Şti.")
                m_telefon = st.text_input("Telefon Numarası", placeholder="Örn: 0532 000 00 00")
                m_email = st.text_input("Müşteri E-Postası * (Fatura bu adrese gönderilecektir)", placeholder="ornek@musteri.com")
            with col_u2:
                m_adres = st.text_area("Müşteri Adresi *", placeholder="Açık adres...")
                m_vergi = st.text_input("Vergi Kimlik No / TCKN", placeholder="İsteğe bağlı")
                
            if st.form_submit_button("Müşteriyi Kaydet", use_container_width=True):
                if not m_unvan.strip() or not m_adres.strip():
                    st.error("Lütfen müşterinin adını ve adresini doldurunuz.")
                else:
                    conn = get_db_connection()
                    cursor = conn.cursor()
                    cursor.execute("""
                        INSERT INTO musteriler (sirket_id, unvan, adres, telefon, email, vergi_no, kayit_tarihi)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                    """, (sirket_id, m_unvan.strip(), m_adres.strip(), m_telefon.strip(), m_email.strip(), m_vergi.strip(), str(date.today())))
                    conn.commit()
                    conn.close()
                    st.success(f"'{m_unvan}' müşterisi eklendi.")
                    st.rerun()