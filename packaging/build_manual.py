"""Build DennCad-Manual.pdf next to the app. Run from the ArchCAD folder.

reportlab is only needed to build the manual. It is not part of the installer.
"""
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    Image, KeepTogether, ListFlowable, ListItem, PageBreak, Paragraph,
    SimpleDocTemplate, Spacer, Table, TableStyle,
)

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'DennCad-Manual.pdf'
STORE = ROOT / 'store'

DISCLAIMER = (
    'These estimates and code tables are guides only. '
    'Check them against the local building code before you order or build.'
)


def shot(name, caption, styles):
    path = STORE / name
    if not path.is_file():
        raise SystemExit(f'missing screenshot {path}')
    width = 7.1 * inch
    height = width * 1080 / 1920
    return KeepTogether([
        Image(str(path), width=width, height=height),
        Spacer(1, 4),
        Paragraph(caption, styles['caption']),
        Spacer(1, 10),
    ])


def tool_table(styles):
    body = styles['body']
    head = styles['th']
    rows = [[
        Paragraph('<b>Key</b>', head),
        Paragraph('<b>Tool</b>', head),
        Paragraph('<b>What it does</b>', head),
    ]]
    data = [
        ('S', 'Select', 'Move and resize what is already on the sheet.'),
        ('M', 'Room', 'Draw a room. R does not select this tool.'),
        ('W', 'Wall', 'Draw a wall. Pick the wall type on the Design tab.'),
        ('D', 'Door', 'Place a door. A click near a wall sits the door on that wall.'),
        ('N', 'Window', 'Place a window.'),
        ('E', 'Dim', 'Add a dimension.'),
        ('P', 'Post', 'Place a post. Auto-fill Posts builds a grid.'),
        ('J', 'Joists', 'Fill a bay with joists.'),
        ('F', 'Shape', 'Draw a rectangle or an ellipse.'),
        ('L', 'Line', 'Draw one line, then return to Select.'),
        ('T', 'Text', 'Place a note.'),
        ('R', 'Rotate', 'Turn the selected door, window, or fixture 90 degrees. Shift+R turns the other way.'),
    ]
    for key, name, what in data:
        rows.append([
            Paragraph(key, body),
            Paragraph(name, body),
            Paragraph(what, body),
        ])
    table = Table(rows, colWidths=[0.7 * inch, 1.1 * inch, 5.3 * inch], repeatRows=1)
    table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#1a1a1a')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('GRID', (0, 0), (-1, -1), 0.4, colors.HexColor('#cccccc')),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 4),
        ('RIGHTPADDING', (0, 0), (-1, -1), 4),
        ('TOPPADDING', (0, 0), (-1, -1), 3),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
        ('BACKGROUND', (0, 1), (-1, -1), colors.HexColor('#fafafa')),
    ]))
    return table


def bullets(items, styles):
    return ListFlowable(
        [ListItem(Paragraph(text, styles['body']), leftIndent=12) for text in items],
        bulletType='bullet', start='circle', leftIndent=16, bulletFontName='Helvetica',
        bulletFontSize=8, spaceBefore=2, spaceAfter=6,
    )


def build():
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(
        name='cover', parent=styles['Title'], fontName='Helvetica-Bold',
        fontSize=28, leading=32, textColor=colors.HexColor('#1a1a1a'),
        alignment=TA_LEFT, spaceAfter=6,
    ))
    styles.add(ParagraphStyle(
        name='sub', parent=styles['Normal'], fontName='Helvetica',
        fontSize=12, leading=16, textColor=colors.HexColor('#333333'), spaceAfter=12,
    ))
    styles.add(ParagraphStyle(
        name='h', parent=styles['Heading1'], fontName='Helvetica-Bold',
        fontSize=16, leading=20, textColor=colors.HexColor('#1a1a1a'),
        spaceBefore=12, spaceAfter=8,
    ))
    styles.add(ParagraphStyle(
        name='subhead', parent=styles['Heading2'], fontName='Helvetica-Bold',
        fontSize=13, leading=16, textColor=colors.HexColor('#1a1a1a'),
        spaceBefore=10, spaceAfter=4,
    ))
    styles.add(ParagraphStyle(
        name='body', parent=styles['Normal'], fontName='Helvetica',
        fontSize=10.5, leading=14, textColor=colors.HexColor('#222222'), spaceAfter=6,
    ))
    styles.add(ParagraphStyle(
        name='note', parent=styles['Normal'], fontName='Helvetica-Oblique',
        fontSize=10.5, leading=14, textColor=colors.HexColor('#333333'),
        backColor=colors.HexColor('#f4f1ea'), borderPadding=8, spaceBefore=4, spaceAfter=10,
    ))
    styles.add(ParagraphStyle(
        name='caption', parent=styles['Normal'], fontName='Helvetica-Oblique',
        fontSize=9, leading=12, textColor=colors.HexColor('#444444'), spaceAfter=2,
    ))
    styles.add(ParagraphStyle(
        name='th', parent=styles['Normal'], fontName='Helvetica-Bold',
        fontSize=9, leading=12, textColor=colors.white,
    ))

    story = []
    story.append(Paragraph('DennCad', styles['cover']))
    story.append(Paragraph(
        'Floor plans, a 3D view, and a material list. Version 1.0.2.',
        styles['sub']))
    story.append(Paragraph(DISCLAIMER, styles['note']))
    story.append(Paragraph(
        'DennCad is a desktop drawing program from DennTech. '
        'You draw the plan. The program counts lumber, sheet goods, openings, and '
        'the other lines it knows how to count. It also checks a few sizes against '
        'published IRC tables. Those tables start from Kentucky numbers. If you '
        'build somewhere else, put your own numbers in.',
        styles['body']))
    story.append(Paragraph(
        'The program does not collect data. Drawings stay in the .acad file you '
        'save. Prices and code numbers stay on this computer. There is no account.',
        styles['body']))

    story.append(Paragraph('First launch', styles['h']))
    story.append(Paragraph(
        'The first time DennCad opens, a short note says the estimates and the '
        'code tables are guides only. The same sentence is in Help, About, on the '
        'Results page, in Copy list, in every CSV export, and along the bottom of '
        'a printed sheet. After the first launch the popup stays dismissed.',
        styles['body']))
    story.append(Paragraph(
        'An empty sheet offers three starts: House, Pole barn, and Blank plan. '
        'House draws the 24 by 40 two-bedroom plan. Pole barn draws a 30 by 40 '
        'shop. Blank plan clears the card so you can draw from scratch.',
        styles['body']))

    story.append(Paragraph('The window', styles['h']))
    story.append(Paragraph(
        'The ribbon is across the top. Home holds file, view, and the drawing tools. '
        'Design holds snap, the active layer, and the sizes for the current tool. '
        'Page holds the paper size and print.',
        styles['body']))
    story.append(Paragraph(
        'Elements, on the left, is the fixture catalog. Properties, on the right, '
        'edits the selected item in feet and inches. The estimator sits under that, '
        'or beside it, and can be undocked. Closing a floating panel puts it back '
        'on the side. It does not disappear.',
        styles['body']))
    story.append(shot(
        '01-floor-plan.png',
        'The 24 by 40 sample house. Elements is on the left. The estimator is on the right.',
        styles))

    story.append(Paragraph('Sample projects', styles['h']))
    story.append(Paragraph(
        'File, Sample projects opens a drawing that ships with DennCad. None of '
        'them is a client job.',
        styles['body']))
    story.append(bullets([
        'Garage, 24 by 24. A two-car garage shell.',
        'Deck, 12 by 16. An open deck.',
        'Small house, 24 by 40. Two bedrooms, one bath, a kitchen, and a living room.',
    ], styles))
    story.append(Paragraph(
        'Open one, look at the 3D view, and run Calculate Materials. That is the '
        'fastest way to see what the program does. Save As if you want to keep a copy. '
        'The samples themselves stay in the samples folder next to the program.',
        styles['body']))
    story.append(shot(
        '06-deck.png',
        'The 12 by 16 deck sample.',
        styles))

    story.append(Paragraph('Drawing', styles['h']))
    story.append(Paragraph(
        'Pick a tool from the ribbon or press its key. The status bar names the tool. '
        'Arrow keys nudge a selection. Delete removes it. Ctrl+Z undoes.',
        styles['body']))
    story.append(tool_table(styles))
    story.append(Spacer(1, 8))
    story.append(Paragraph(
        'R only rotates. It does not switch you to the Room tool. Room is the M key. '
        'If a text box or a number box has the cursor, R types the letter and the '
        'sheet does not turn.',
        styles['body']))
    story.append(Paragraph(
        'A door or window dropped within 36 inches of a wall sits on that wall and '
        'turns with it. Farther away, it stays where you dropped it. Fixtures come '
        'from the Elements catalog, not from a ribbon tool.',
        styles['body']))

    story.append(Paragraph('Catalogs', styles['h']))
    story.append(Paragraph(
        'Elements, Fixtures and Symbols, lists kitchens, baths, bedrooms, living rooms, '
        'stairs, electrical, HVAC, plumbing, and the other groups. Click a tile to '
        'arm it, then click the sheet to place it. Select the symbol and press R to turn it.',
        styles['body']))
    story.append(shot(
        '02-catalogs.png',
        'The Kitchen catalog: sinks, a refrigerator, ranges, a dishwasher, a microwave, a wall oven, a cooktop, and a hood.',
        styles))

    story.append(Paragraph('The material list', styles['h']))
    story.append(Paragraph(
        'The estimator has one page at a time: Building, Openings, Foundation, '
        'Sub-floor, Walls, Roof, Code, Options, and Results. The footer has Code Check, '
        'View 3D, and Calculate Materials. The arrow on Calculate Materials switches '
        'between the whole project and the current selection.',
        styles['body']))
    story.append(Paragraph(
        'Presets draw a plan and fill the settings. Load Preset is the usual way to '
        'start a garage, a deck, a pole barn, or a house. After it loads, the sheet '
        'is a normal drawing. Change a room size on the Building page and the walls move. '
        'Undo puts them back.',
        styles['body']))
    story.append(Paragraph(
        'Calculate Materials reads the drawing and writes the list. Copy list puts the '
        'text on the clipboard. Export CSV writes a file. Both include the disclaimer. '
        'A printed drawing carries the same sentence along the bottom of the page.',
        styles['body']))
    story.append(shot(
        '03-estimate.png',
        'Results for the sample house. The disclaimer sits under the job line.',
        styles))
    story.append(Paragraph(
        'A few counting rules are worth knowing before you order:',
        styles['body']))
    story.append(bullets([
        'Width is the front wall. Depth is the eave.',
        'Joists run the short side of the plan.',
        'Metal roofing is ordered as 3-foot sheets across the eave.',
        'Stairs are measured from the floor to the top of the structure. The stair line stays a cut list, not a price.',
        'Lines that the program cannot count as a product are marked Allowance.',
    ], styles))

    story.append(Paragraph('Your prices and your code numbers', styles['h']))
    story.append(Paragraph(
        'Tools, Local prices and code opens the settings. The file is saved under '
        'your local app data, in DennCad\\defaults.json. It is not in Program Files, '
        'so you can change it without being an administrator.',
        styles['body']))
    story.append(Paragraph(
        'The code numbers start as the Kentucky figures: 20 psf ground snow, '
        '24 inches of frost, 40 psf floor live load, 40 psf deck live load, '
        '10 psf dead load, and 1,500 psf soil bearing. Type the numbers your '
        'local code uses. The dock lists for snow, soil, and frost follow that file. '
        'Picking a built-in list item, such as 30 psf snow, overrides the saved snow '
        'for that run.',
        styles['body']))
    story.append(Paragraph(
        'The span tables themselves do not change. They stay the published IRC tables '
        'for 20 psf snow, 40 psf live load, and 10 psf dead load. If you enter a '
        'different snow, live load, or dead load, the code check adds a warning that '
        'says so. It does not pretend the span changed.',
        styles['body']))
    story.append(Paragraph(
        'Prices are optional. Add a row when you want a dollar figure on a material '
        'line. The text has to appear in the description. Unit can be blank, or it '
        'can be pcs, lf, sheets, or whatever that line uses. The first matching row '
        'wins. Hours are for that line. They are not multiplied by the quantity. '
        'Labor dollars are those hours times the hourly rate, and only when both are '
        'above zero. Leave the price list empty and the CSV stays a quantity list.',
        styles['body']))
    story.append(shot(
        '05-settings.png',
        'Local prices and code. These example prices are typed for the picture. A new install starts with an empty price list.',
        styles))

    story.append(Paragraph('Code check', styles['h']))
    story.append(Paragraph(
        'Code Check walks the drawing against the IRC tables DennCad ships, using '
        'the frost depth and the soil bearing from your settings. Results land on '
        'the Results page, under Code check. Errors, warnings, and passing lines '
        'are marked. Export code CSV writes them out, with the same disclaimer on '
        'the last line.',
        styles['body']))
    story.append(Paragraph(
        'Auto-draw missing will add the pieces the checker knows how to draw. It '
        'will not invent a beam the table ran out of. A 2x12+ note means the table '
        'ran out and the member needs an engineer.',
        styles['body']))

    story.append(Paragraph('The 3D view', styles['h']))
    story.append(Paragraph(
        'View, 3D View, or Ctrl+3, or the View 3D button. The sheet needs a room, '
        'a wall, or a post. An empty sheet asks you to draw something first.',
        styles['body']))
    story.append(Paragraph(
        'Drag with the left button to orbit. Drag with the right button to pan. '
        'The wheel zooms. The top row sets the build stage, the view, the siding, '
        'the wall color, Save Image, and Reset View. A right-click holds the rest: '
        'Roof off, elevations, the sun, a section cut, and the saved scenes.',
        styles['body']))
    story.append(Paragraph(
        'Build walks the same model from framing, to sheathing, to the exterior, '
        'to drywall, to furnished. Roof off drops the roof and the ceiling so you '
        'can see the plan at any of those stages. The floor plan stays open behind '
        'the 3D window.',
        styles['body']))
    story.append(shot(
        '04-3d.png',
        'The sample house in the shaded 3D view.',
        styles))

    story.append(Paragraph('Print and files', styles['h']))
    story.append(Paragraph(
        'File, Save writes a .acad file. Double-click that file later and DennCad '
        'opens it. File, Print and Export PDF draw the sheet in black on white, to '
        'the paper size on the Page tab. The disclaimer is printed along the bottom. '
        'It is not a stamp across the plan.',
        styles['body']))
    story.append(Paragraph(
        'The material list is separate. Use Copy list or Export CSV on the Results '
        'page when you want the quantities. Those files carry the disclaimer too.',
        styles['body']))

    story.append(Paragraph('Help', styles['h']))
    story.append(Paragraph(
        'Help, DennCad Manual opens this PDF from the folder the program was '
        'installed in. Help, Privacy opens the privacy page, which says the program '
        'collects no data. Help, About repeats the disclaimer.',
        styles['body']))
    story.append(Paragraph('Support', styles['subhead']))
    story.append(Paragraph(
        'DennTech<br/>PO Box 0135<br/>Clarkson, KY 42726<br/>'
        'support@denntech.io',
        styles['body']))
    story.append(Paragraph(
        'DennCad does not collect data. It does not send the drawing, the prices, '
        'or the code numbers anywhere.',
        styles['body']))

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFillColor(colors.HexColor('#444444'))
        canvas.setFont('Helvetica', 8)
        canvas.drawString(0.75 * inch, 0.45 * inch, 'DennCad  ·  guides only, check local code')
        canvas.drawRightString(7.75 * inch, 0.45 * inch, f'{doc.page}')
        canvas.restoreState()

    doc = SimpleDocTemplate(
        str(OUT), pagesize=letter,
        leftMargin=0.7 * inch, rightMargin=0.7 * inch,
        topMargin=0.65 * inch, bottomMargin=0.7 * inch,
        title='DennCad Manual', author='DennTech',
    )
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    print(f'wrote {OUT} ({OUT.stat().st_size} bytes)')


if __name__ == '__main__':
    build()
