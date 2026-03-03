from fpdf import FPDF

class PDF(FPDF):
    def header(self):
        # Logo / Title
        logo_path = "C:/Users/arnol/Downloads/BHB Logo.png"
        logo_width = 60
        self.image(logo_path, x=(self.w - logo_width) / 2, y=5, w=logo_width)
        self.ln(32)

    def section_title(self, title):
        self.set_font('Arial', 'B', 12)
        self.set_fill_color(220, 220, 220)
        self.cell(0, 8, title, 0, 1, 'L', 1)
        self.ln(2)

    def checkbox(self, label, x_offset=0):
        self.set_font('Arial', '', 11)
        self.cell(5, 5, '', 1, 0)  # Box
        self.cell(2, 5, '', 0, 0)  # Spacer
        self.cell(len(label)*2.5, 5, label, 0, 0)
        self.cell(x_offset, 5, '', 0, 0) # Spacer to next item

pdf = PDF()
pdf.add_page()
pdf.set_auto_page_break(auto=True, margin=15)

pdf.ln(13)

# --- Personal Information ---
pdf.section_title("I. Personal Information")
pdf.set_font('Arial', '', 11)

pdf.cell(95, 10, "Full Name: _________________________________", 0, 0)
pdf.cell(95, 10, "Date: _______________________", 0, 1)

pdf.cell(95, 10, "Address: ___________________________________", 0, 0)
pdf.cell(95, 10, "City/State/Zip: ________________", 0, 1)

pdf.cell(95, 10, "Phone (Cell): _______________________________", 0, 0)
pdf.cell(95, 10, "Email: ______________________", 0, 1)
pdf.ln(3)

# 18+ and Legal Work
pdf.cell(95, 8, "Are you 18 years of age or older?", 0, 0)
pdf.checkbox("Yes", 5)
pdf.checkbox("No", 10)
pdf.ln(8)

pdf.cell(95, 8, "Legally authorized to work in the US?", 0, 0)
pdf.checkbox("Yes", 5)
pdf.checkbox("No", 10)
pdf.ln(10)

# --- Locations & Position ---
pdf.section_title("II. Desired Location & Position")
pdf.set_font('Arial', 'B', 11)
pdf.cell(40, 10, "Location:", 0, 0)
pdf.set_font('Arial', '', 11)
pdf.checkbox("Kingsville", 15)
pdf.checkbox("Alice", 15)
pdf.ln(10)

pdf.set_font('Arial', 'B', 11)
pdf.cell(40, 10, "Position:", 0, 0)
pdf.set_font('Arial', '', 11)
# Row 1
pdf.checkbox("Wait Staff", 10)
pdf.checkbox("Host", 10)
pdf.checkbox("Busser", 10)
pdf.checkbox("Bartender", 10)
pdf.ln(8)
# Row 2 (Indented to match)
pdf.cell(40, 10, "", 0, 0) 
pdf.checkbox("Grill", 18)
pdf.checkbox("Food Prep", 9)
pdf.checkbox("Fryer", 18)
pdf.checkbox("Batter", 10)
pdf.ln(12)

# --- Availability ---
pdf.section_title("III. Availability")
pdf.set_font('Arial', 'I', 10)
pdf.cell(0, 8, "Please indicate the times you are available to work each day.", 0, 1)
pdf.cell(0, 5, "Morning Shift: ~10am - 5pm  |  Night Shift: ~4pm - 12am", 0, 1)
pdf.ln(3)

# Grid Header
pdf.set_font('Arial', 'B', 10)
days = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]
pdf.cell(30, 8, "", 1, 0, 'C')
for day in days:
    pdf.cell(22, 8, day, 1, 0, 'C')
pdf.ln()

# Grid Rows
pdf.set_font('Arial', '', 10)
for label in ["FROM", "TO"]:
    pdf.cell(30, 10, label, 1, 0, 'C')
    for _ in days:
        pdf.cell(22, 10, "", 1, 0, 'C')
    pdf.ln()

pdf.ln(2)
pdf.cell(0, 10, "Total hours desired per week: __________", 0, 1)
pdf.ln(5)

# --- Experience ---
pdf.section_title("IV. Work Experience (Most Recent)")
pdf.set_font('Arial', '', 10)

# Table Header
pdf.set_fill_color(240, 240, 240)
pdf.cell(60, 8, "Company Name", 1, 0, 'L', 1)
pdf.cell(50, 8, "Position", 1, 0, 'L', 1)
pdf.cell(40, 8, "Dates", 1, 0, 'L', 1)
pdf.cell(40, 8, "Reason for Leaving", 1, 1, 'L', 1)

# Empty Rows
for i in range(3):
    pdf.cell(60, 8, "", 1, 0)
    pdf.cell(50, 8, "", 1, 0)
    pdf.cell(40, 8, "", 1, 0)
    pdf.cell(40, 8, "", 1, 1)
    # Duties line
    pdf.set_font('Arial', 'I', 9)
    pdf.cell(190, 6, "   Duties: ______________________________________________________________________", "LRB", 1)
    pdf.set_font('Arial', '', 10)

pdf.ln(5)

# --- Questionnaire ---
pdf.section_title("V. Questionnaire")
pdf.set_font('Arial', '', 10)

questions = [
    "1. If hired, how long do you plan to work with Big House Burgers?",
    "2. If hired, what is a good reason for you to call in to work?",
    "3. Do you have reliable transportation to get to and from work?   [ ] Yes   [ ] No",
    "4. Do you work well with others? Is 'working others' hard for you?",
    "5. What can you offer BHB that will make you stand out from other workers?"
]

for q in questions:
    pdf.multi_cell(0, 6, q)
    if "Yes" not in q: # Don't add a line if it's a checkbox question
        pdf.cell(0, 8, "_"*95, 0, 1)
    pdf.ln(2)

# --- Signature ---
pdf.ln(5)
pdf.set_font('Arial', 'I', 9)
pdf.multi_cell(0, 5, "I certify that my answers are true and complete. If this application leads to employment, I understand that false or misleading information in my application or interview may result in my release.")
pdf.ln(8)

pdf.set_font('Arial', 'B', 11)
pdf.cell(110, 10, "Signature: ___________________________________", 0, 0)
pdf.cell(0, 10, "Date: _______________", 0, 1)

# Save to Desktop
output_path = "C:/Users/arnol/OneDrive/Desktop/BigHouseBurgers_Application.pdf"
pdf.output(output_path)
print(f"PDF Generated Successfully: {output_path}")