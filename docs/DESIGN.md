# Finexy Dashboard Design System

## 1. Overview

Dokumen ini menjadi panduan implementasi dashboard finansial berdasarkan referensi UI Finexy dan identitas visual logo USA Esports.

Arah visual dashboard:
- Modern, minimalis, tegas, dan profesional.
- Menggunakan merah, biru, dan hitam sebagai warna identitas utama.
- Putih dan abu-abu netral menjadi warna pendukung agar dashboard tetap ringan.
- Memprioritaskan keterbacaan angka, status transaksi, dan informasi finansial.
- Menggunakan Phosphor Icons sebagai satu-satunya icon library.

## 2. Design Direction

### Visual characteristics

- Clean dashboard dengan permukaan putih.
- Background aplikasi abu-abu sangat muda.
- Card putih dengan border tipis dan rounded corner.
- Merah sebagai aksen utama dan penanda aksi penting.
- Biru sebagai aksen sekunder, terutama untuk informasi, grafik, dan navigasi pendukung.
- Hitam atau charcoal untuk teks utama, tombol utama, dan elemen dengan kontras tinggi.
- Shadow tipis. Hindari efek glow dan gradient yang berlebihan.

### Design principles

1. Clarity. Angka finansial harus mudah ditemukan.
2. Consistency. Terapkan token warna, radius, spacing, dan typography secara konsisten.
3. Scannability. Gunakan label singkat dan hierarki informasi yang jelas.
4. Restraint. Gunakan warna aksen secara terukur.
5. Responsive. Pertahankan prioritas informasi pada layar kecil.

## 3. Color System

Palet utama mengambil karakter merah dan hitam dari logo referensi. Biru digunakan sebagai warna identitas pendamping agar sistem visual memiliki tiga warna utama.

### Brand colors

| Token | Hex | Usage |
|---|---|---|
| `--color-brand-red` | `#BD1A2D` | Primary action, active state, highlight, negative emphasis |
| `--color-brand-red-hover` | `#A91527` | Hover dan pressed state merah |
| `--color-brand-red-soft` | `#FCEDEF` | Soft background untuk elemen merah |
| `--color-brand-blue` | `#174A7E` | Secondary action, chart series, link, informational highlight |
| `--color-brand-blue-hover` | `#123B65` | Hover dan pressed state biru |
| `--color-brand-blue-soft` | `#EAF1F8` | Soft background untuk elemen biru |
| `--color-brand-black` | `#101114` | Heading, primary text, dark button |
| `--color-brand-black-soft` | `#24262B` | Secondary dark surface |

### Neutral and semantic colors

| Token | Hex | Usage |
|---|---|---|
| `--color-background` | `#F5F6F8` | Main application background |
| `--color-surface` | `#FFFFFF` | Cards, panels, navigation |
| `--color-surface-muted` | `#F8F9FB` | Table header dan secondary surface |
| `--color-text` | `#17191D` | Main text |
| `--color-text-secondary` | `#6F737B` | Supporting text dan label |
| `--color-text-muted` | `#9A9EA6` | Placeholder dan metadata |
| `--color-border` | `#E8E9ED` | Border dan separator |
| `--color-success` | `#27845B` | Completed dan positive trend |
| `--color-warning` | `#C18A22` | In progress |
| `--color-danger` | `#BD1A2D` | Pending error dan negative trend |

### Color usage rules

- Merah adalah primary brand color. Gunakan untuk primary CTA, active indicator, dan highlight yang perlu perhatian.
- Biru adalah secondary brand color. Gunakan untuk secondary CTA, link, informasi, dan salah satu seri grafik.
- Hitam digunakan untuk teks utama, heading, dan tombol dark.
- Jangan menggunakan merah dan biru pada setiap komponen secara bersamaan. Pilih satu aksen sesuai konteks.
- Status wajib memiliki label teks. Jangan mengandalkan warna saja.
- Gunakan warna semantic untuk status transaksi. Merah brand dapat digunakan untuk status gagal atau pending, hijau untuk completed, dan kuning untuk in progress.
- Pastikan teks memiliki kontras yang cukup terhadap background.

### CSS tokens

```css
:root {
  --color-brand-red: #BD1A2D;
  --color-brand-red-hover: #A91527;
  --color-brand-red-soft: #FCEDEF;

  --color-brand-blue: #174A7E;
  --color-brand-blue-hover: #123B65;
  --color-brand-blue-soft: #EAF1F8;

  --color-brand-black: #101114;
  --color-brand-black-soft: #24262B;

  --color-background: #F5F6F8;
  --color-surface: #FFFFFF;
  --color-surface-muted: #F8F9FB;

  --color-text: #17191D;
  --color-text-secondary: #6F737B;
  --color-text-muted: #9A9EA6;
  --color-border: #E8E9ED;

  --color-success: #27845B;
  --color-warning: #C18A22;
  --color-danger: #BD1A2D;
}
```

## 4. Typography

Gunakan Inter, Manrope, atau font sans-serif yang sudah tersedia di project.

| Style | Size | Weight | Usage |
|---|---:|---:|---|
| Page heading | 28–32px | 600–700 | Greeting dan judul halaman |
| Section heading | 16–18px | 600 | Judul card dan section |
| Metric value | 24–30px | 600 | Saldo dan metrik utama |
| Body | 13–14px | 400–500 | Konten utama |
| Label | 11–12px | 400–500 | Label card dan metadata |
| Table text | 12–13px | 400–500 | Isi tabel |
| Small metadata | 10–11px | 400 | Tanggal dan keterangan |

Typography rules:
- Gunakan line-height 1.4–1.6 untuk teks biasa.
- Gunakan tabular numerals untuk angka finansial.
- Batasi variasi font weight.
- Pastikan label kecil tetap terbaca.

## 5. Layout and Grid

### Application shell

Desktop terdiri dari sidebar vertikal, top navigation, dan main content. Background aplikasi menggunakan abu-abu sangat muda. Setiap widget ditempatkan di dalam card putih.

### Recommended dimensions

| Element | Recommendation |
|---|---|
| Sidebar width | 64–76px |
| Main content padding | 24–32px |
| Top navigation height | 56–64px |
| Card radius | 16–20px |
| Small control radius | 10–12px |
| Card padding | 16–20px |
| Grid gap | 12–16px |
| Main content max width | 1440px |

Gunakan CSS Grid untuk dashboard. Pada desktop, susun area saldo, limit, dan kartu pada kolom kiri. Susun metrik, grafik, dan aktivitas pada area kanan.

### Responsive behavior

- Desktop ≥ 1200px: sidebar terlihat dan dashboard memakai multi-column grid.
- Tablet 768–1199px: gunakan sidebar compact dan widget dua kolom.
- Mobile < 768px: gunakan top bar ringkas atau bottom navigation. Susun widget satu kolom.
- Tabel aktivitas berubah menjadi transaction list berbentuk card pada mobile.
- Hindari horizontal page scrolling.
- Tempatkan saldo dan metrik utama di bagian atas.

## 6. Navigation

### Sidebar

Sidebar menggunakan surface putih, bentuk vertikal, dan rounded corner.

Urutan ikon:
1. Appearance
2. Dashboard
3. Calendar
4. Messages
5. Documents
6. Users
7. Services atau layers
8. Settings
9. Help
10. Sign out

Ketentuan:
- Gunakan Phosphor Icons ukuran 18–20px.
- Item aktif memakai background hitam dengan ikon putih.
- Item nonaktif memakai warna ikon abu-abu gelap.
- Tooltip muncul ketika sidebar dalam mode compact.
- Pisahkan navigasi utama dan bantuan di bagian bawah.

### Top navigation

Berisi logo dan nama aplikasi, menu Overview, Activity, Manage, Program, Account, Reports, search, notification, information, dan profile.

Menu aktif dapat menggunakan background hitam. Gunakan merah sebagai indikator aktif alternatif, misalnya underline atau dot kecil. Hindari memenuhi seluruh navigation dengan blok merah.

## 7. Dashboard Sections

### 7.1 Greeting header

Tampilkan sapaan personal, misalnya `Good morning, Sajibur`, beserta supporting text singkat. Gunakan heading 28–32px dengan warna hitam.

### 7.2 Total Balance card

Konten:
- Label Total Balance.
- Nilai saldo utama.
- Currency selector.
- Persentase perubahan.
- Tombol Transfer dan Request.
- Ringkasan wallet berdasarkan mata uang.

Wallet item menampilkan simbol atau flag mata uang, kode mata uang, saldo, limit, dan status.

Interaksi:
- Currency selector membuka daftar mata uang.
- Transfer dan Request menjadi action utama.
- Wallet item membuka detail wallet.

### 7.3 Financial metric cards

Tampilkan Total Earnings, Total Spending, Total Income, dan Total Revenue.

Setiap card memiliki label, ikon, nilai utama, persentase perubahan, dan periode pembanding. Gunakan card putih untuk sebagian besar metrik. Satu card dapat memakai background merah sebagai highlight. Gunakan biru untuk aksen sekunder pada metrik tertentu.

### 7.4 Total Income chart

Card grafik berisi judul, deskripsi, legend, grafik bulanan, dan label periode.

Rekomendasi warna:
- Profit: merah `#BD1A2D`.
- Loss atau comparison series: biru `#174A7E`.
- Axis dan gridline: abu-abu netral.

Bar memiliki sudut membulat. Gridline tidak boleh dominan. Tooltip menampilkan nilai detail ketika data point diarahkan atau dipilih. Sertakan legend dan label agar informasi tidak bergantung pada warna saja.

### 7.5 Monthly Spending Limit

Konten:
- Judul Monthly Spending Limit.
- Progress bar horizontal.
- Nilai yang sudah digunakan.
- Total limit.

Track memakai abu-abu muda. Fill memakai merah brand. Tambahkan nilai numerik agar progress mudah dipahami.

### 7.6 My Cards

Tampilkan kartu pembayaran dengan dua variasi:
- Dark card menggunakan hitam atau charcoal.
- Accent card menggunakan merah atau biru.

Konten kartu:
- Status aktif.
- Card network mark.
- Nomor kartu yang disamarkan.
- Expiration date.
- CVV yang disamarkan.

Aksi Add new berada pada header section. Jangan tampilkan nomor kartu lengkap atau CVV asli.

### 7.7 Recent Activities

Tampilkan aktivitas finansial dalam tabel.

Kolom:
- Checkbox.
- Order ID.
- Activity.
- Price.
- Status.
- Date.
- More actions.

Fitur:
- Search.
- Filter.
- Row selection.
- More actions.
- Status indicator.

Header tabel menggunakan background abu-abu sangat muda. Setiap row memiliki tinggi yang nyaman dan separator tipis.

## 8. Component Specifications

### Card

- Background putih.
- Border 1px `--color-border`.
- Radius 16–20px.
- Padding 16–20px.
- Hindari shadow tebal.
- Gunakan struktur header, content, dan optional footer.

### Button

| Variant | Appearance | Usage |
|---|---|---|
| Primary | Red background, white text | Main action |
| Secondary | Blue background, white text | Secondary important action |
| Dark | Black background, white text | High-contrast action |
| Neutral | Light gray background | Supporting action |
| Ghost | Transparent background | Icon action dan menu |

Button rules:
- Tinggi kontrol utama 36–42px.
- Gunakan label yang jelas.
- Icon-only button wajib memiliki accessible label atau tooltip.
- Sediakan hover, focus, active, dan disabled state.

### Input and Search

- Background putih.
- Border netral.
- Radius 10–12px.
- Search icon berada di sisi kiri.
- Placeholder menggunakan warna muted.
- Focus state memakai border atau ring biru.

### Table

- Header memakai surface muted.
- Row separator tipis.
- Checkbox di kolom pertama.
- Status menggunakan dot dan label.
- Angka dan tanggal memiliki alignment konsisten.
- Sediakan empty, loading, dan error state.

### Progress bar

- Track abu-abu muda.
- Fill merah.
- Tinggi 7–9px.
- Radius penuh.

## 9. Icon System: Phosphor

Gunakan Phosphor Icons sebagai satu-satunya icon library utama.

- Website: https://phosphoricons.com/
- React package: `@phosphor-icons/react`

Install:

```bash
npm install @phosphor-icons/react
```

### Icon mapping

| UI element | Phosphor icon component |
|---|---|
| Search | `MagnifyingGlass` |
| Notifications | `Bell` |
| Information | `Info` |
| Theme / light mode | `Sun` |
| Theme / dark mode | `Moon` |
| Dashboard | `SquaresFour` |
| Activity / history | `ClockCounterClockwise` |
| Calendar | `CalendarBlank` |
| Messages | `EnvelopeSimple` |
| Documents | `FileText` |
| Users | `Users` |
| Services / layers | `Stack` |
| Settings | `GearSix` |
| Help | `Question` |
| Sign out | `SignOut` |
| Transfer | `ArrowsLeftRight` |
| Request | `ArrowBendDownLeft` |
| Wallet | `Wallet` |
| Earnings | `TrendUp` |
| Spending | `CreditCard` |
| Income | `Coins` |
| Revenue | `Money` |
| Add | `Plus` |
| Filter | `Funnel` |
| More actions | `DotsThree` |
| Card | `Cardholder` |
| Status completed | `CheckCircle` |
| Status pending | `Clock` |
| Status in progress | `CircleNotch` |

### Icon styling

- Default size 18px.
- Sidebar size 19–20px.
- Metric icon size 15–16px.
- Gunakan `weight="regular"` untuk navigasi.
- Gunakan `weight="fill"` untuk selected state jika diperlukan.
- Gunakan `weight="bold"` secara terbatas.
- Jangan mencampur Phosphor dengan Lucide, Font Awesome, Material Icons, atau emoji sebagai ikon interface.

React example:

```tsx
import {
  Bell,
  MagnifyingGlass,
  SquaresFour,
  Wallet,
} from "@phosphor-icons/react";

export function DashboardActions() {
  return (
    <div className="dashboard-actions">
      <button type="button" aria-label="Search">
        <MagnifyingGlass size={18} weight="regular" />
      </button>

      <button type="button" aria-label="Notifications">
        <Bell size={18} weight="regular" />
      </button>

      <button type="button" aria-label="Dashboard">
        <SquaresFour size={20} weight="regular" />
      </button>

      <button type="button" aria-label="Wallet">
        <Wallet size={20} weight="regular" />
      </button>
    </div>
  );
}
```

## 10. Interaction and States

Setiap komponen interaktif harus memiliki state yang jelas.

- Hover: perubahan background atau warna secara halus.
- Focus: visible focus ring untuk keyboard navigation.
- Active: warna dan background menunjukkan pilihan aktif.
- Disabled: kontras diturunkan tanpa menghilangkan keterbacaan.
- Loading: gunakan skeleton untuk card dan table.
- Empty: tampilkan pesan dan tindakan yang relevan.
- Error: jelaskan masalah dan sediakan tindakan untuk mencoba kembali.

Gunakan transisi sekitar 150–200ms. Hindari animasi berlebihan.

## 11. Accessibility

- Gunakan semantic HTML untuk navigation, button, form, table, dan heading.
- Semua icon-only button harus memiliki `aria-label`.
- Jangan menggunakan warna sebagai satu-satunya penanda status.
- Pastikan kontras teks memenuhi WCAG AA.
- Semua kontrol dapat diakses melalui keyboard.
- Tampilkan focus indicator yang terlihat.
- Gunakan format angka, mata uang, dan tanggal secara konsisten.
- Sediakan label yang dapat dibaca screen reader untuk grafik.

## 12. Implementation Notes

- Bangun komponen secara reusable.
- Pisahkan design tokens dari styling komponen.
- Hindari hardcoded color berulang. Gunakan CSS variables.
- Gunakan CSS Grid untuk dashboard dan Flexbox untuk susunan internal card.
- Data finansial berasal dari data layer.
- Buat komponen terpisah untuk Sidebar, TopNavigation, BalanceCard, MetricCard, IncomeChart, SpendingLimit, PaymentCard, dan RecentActivities.
- Pastikan seluruh komponen mendukung responsive layout.
- Samarkan informasi kartu sensitif.

### Suggested component structure

```text
src/
├── components/
│   ├── navigation/
│   │   ├── Sidebar.tsx
│   │   └── TopNavigation.tsx
│   ├── dashboard/
│   │   ├── GreetingHeader.tsx
│   │   ├── BalanceCard.tsx
│   │   ├── WalletList.tsx
│   │   ├── MetricCard.tsx
│   │   ├── IncomeChart.tsx
│   │   ├── SpendingLimit.tsx
│   │   ├── PaymentCards.tsx
│   │   └── RecentActivities.tsx
│   └── ui/
│       ├── Button.tsx
│       ├── Card.tsx
│       ├── IconButton.tsx
│       ├── Input.tsx
│       └── StatusBadge.tsx
├── styles/
│   ├── tokens.css
│   └── global.css
└── pages/
    └── Dashboard.tsx
```

## 13. Final Design Checklist

- [ ] Dashboard mengikuti visual direction referensi.
- [ ] Warna brand utama terdiri dari merah, biru, dan hitam.
- [ ] Merah menjadi primary accent.
- [ ] Biru menjadi secondary accent.
- [ ] Hitam menjadi warna utama untuk teks dan elemen kontras.
- [ ] Background dan surface menggunakan neutral palette.
- [ ] Card memiliki radius dan padding konsisten.
- [ ] Hierarki angka finansial terlihat jelas.
- [ ] Sidebar dan top navigation memiliki active state.
- [ ] Seluruh ikon menggunakan Phosphor Icons.
- [ ] Grafik memiliki legend, label, dan tooltip.
- [ ] Tabel memiliki search, filter, selection, dan status.
- [ ] Layout responsif tanpa horizontal page scrolling.
- [ ] Semua kontrol memiliki focus dan disabled state.
- [ ] Informasi kartu sensitif disamarkan.
