"""Local UI as a two-step workflow, built after the Figma design. All paths refer to the server's local filesystem.

Steps: open map (with basic flight details) → draw & check areas, then export the GeoJSON.
"""
from copy import deepcopy
from datetime import date, datetime
from functools import partial
import json
import os
from pathlib import Path
from uuid import uuid4
from shapely.geometry import Polygon, shape, mapping
from fastapi import Response
from nicegui import app, ui, run
from .core import Project, CATEGORIES, make_feature, project_geometry, file_hash
from .raster import open_project, preview, ensure_raster_summary
from .editing import vertex_positions, move_vertex, edge_midpoints, insert_vertex, remove_vertex
from .detection.contours import simplify_project_outline
from .generalization import _footprint
from .detection import ColorBaseline, accept_proposals
from .tiles import MAX_ZOOM, register, render_tile
GREEN, CYAN, ORANGE, RED = '#2F6B3A', '#0E7490', '#C2410C', '#B42318'
STEPS = ('open', 'areas')
STEP_TITLES = {'open': 'Open map', 'areas': 'Draw & check areas'}
# Basic flight details asked in step 1; only field and date are required.
FLIGHT_BASIC = ('farm', 'flight_date', 'drone_model', 'drone_class', 'flight_altitude_m')
FLIGHT_REQUIRED = ('farm', 'flight_date')
FLIGHT_LABELS = {'farm': 'Field', 'flight_date': 'Flight date', 'drone_model': 'Drone model',
                 'drone_class': 'Drone class', 'flight_altitude_m': 'Flight altitude (m)'}
FLIGHT_PLACEHOLDERS = {'drone_model': 'e.g. DJI Mavic 3 Enterprise RTK'}
AREA_COLORS = {'work_area': '#22C55E', 'navigable_area': '#F97316', 'obstacle': RED}
# Traversability follows the category; users no longer pick it.
TRAVERSAL_BY_CATEGORY = {'work_area': 'traversable', 'navigable_area': 'traversable', 'obstacle': 'non_traversable'}
CATEGORY_LABELS = {'work_area': 'Work area', 'navigable_area': 'Path', 'obstacle': 'Obstacle'}
GROUP_LABELS = {'work_area': ('Work areas', GREEN), 'navigable_area': ('Drivable areas', ORANGE),
                'obstacle': ('Obstacles', RED)}
TRAVERSAL_LABELS = {'unknown': 'unknown', 'traversable': 'drivable', 'non_traversable': 'blocked'}

CSS = f'''
body {{ background: #F4F5F2; color: #1B1F1C;
       font-family: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", system-ui, sans-serif; }}
.nicegui-content {{ padding: 0 !important; gap: 0 !important; }}
.fm-top {{ height: 62px; padding: 0 24px; background: #fff; border-bottom: 1px solid #E3E6E1;
          display: flex; align-items: center; gap: 16px; width: 100%; flex-shrink: 0; }}
.fm-logo {{ width: 36px; height: 36px; border-radius: 10px; background: {GREEN}; color: #fff;
           display: flex; align-items: center; justify-content: center; }}
.fm-title {{ font-size: 16px; font-weight: 700; }}
.fm-chip {{ padding: 6px 12px; border: 1px solid #E3E6E1; border-radius: 999px; font-size: 13px; color: #5B635D; }}
.fm-body {{ display: flex; gap: 16px; padding: 16px; width: 100%; height: calc(100vh - 130px); min-height: 0; }}
.fm-body.nofoot {{ height: calc(100vh - 62px); }}
.fm-side {{ width: 300px; flex-shrink: 0; display: flex; flex-direction: column; gap: 12px; min-height: 0;
           overflow-y: auto; }}
.fm-side.narrow {{ width: 280px; }}
.fm-main {{ flex: 1 1 auto; min-width: 0; display: flex; flex-direction: column; gap: 16px; min-height: 0; }}
.fm-card {{ background: #fff; border: 1px solid #E3E6E1; border-radius: 14px; padding: 16px; }}
.fm-steps {{ padding: 8px; }}
.fm-panel {{ display: flex; flex-direction: column; gap: 14px; }}
.fm-h1 {{ font-size: 24px; font-weight: 700; line-height: 1.2; }}
.fm-h2 {{ font-size: 15px; font-weight: 700; }}
.fm-muted {{ color: #5B635D; font-size: 13px; }}
.fm-sub {{ color: #5B635D; font-size: 12px; }}
.fm-label {{ font-size: 13px; font-weight: 600; color: #3F4741; }}
.fm-label b {{ color: {RED}; }}
.fm-step {{ display: flex; align-items: center; gap: 12px; padding: 10px; border-radius: 10px;
           font-size: 14px; cursor: pointer; }}
.fm-step:hover {{ background: #F4F5F2; }}
.fm-step.active {{ background: #EEF3EE; font-weight: 700; }}
.fm-dot {{ width: 28px; height: 28px; border-radius: 999px; display: flex; align-items: center;
          justify-content: center; font-size: 13px; font-weight: 700; flex-shrink: 0; }}
.fm-dot.done {{ background: #E6F0E7; color: {GREEN}; }}
.fm-dot.now {{ background: {GREEN}; color: #fff; }}
.fm-dot.todo {{ border: 1.5px solid #C9CEC7; color: #5B635D; font-weight: 600; }}
.q-btn.fm-btn {{ border-radius: 10px; font-weight: 600; font-size: 14px; min-height: 40px; padding: 0 16px; }}
.q-btn.fm-big {{ min-height: 44px; padding: 0 20px; }}
.q-btn.fm-secondary {{ background: #fff !important; color: #1B1F1C !important; border: 1px solid #E3E6E1; }}
.q-btn.fm-primary {{ background: {GREEN} !important; color: #fff !important; }}
.q-btn.fm-danger {{ background: #fff !important; color: {RED} !important; border: 1px solid #E3E6E1; }}
.q-btn.fm-btn.disabled {{ background: #EDEFEB !important; color: #7A827C !important; opacity: 1 !important;
                         border-color: #EDEFEB; }}
.q-btn.fm-draw {{ background: {CYAN} !important; color: #fff !important; min-height: 36px; border-radius: 9px;
                 padding: 0 14px; font-size: 13px; }}
.q-btn.fm-detect {{ background: #fff !important; color: #1B1F1C !important; min-height: 36px; border-radius: 9px;
                   padding: 0 14px; font-size: 13px; }}
.fm-foot {{ height: 68px; padding: 0 24px; background: #fff; border-top: 1px solid #E3E6E1; width: 100%;
           display: flex; align-items: center; gap: 16px; flex-shrink: 0; }}
.fm-open {{ flex: 1 1 auto; padding: 28px; display: flex; flex-direction: column; min-height: 0; }}
.fm-open-body {{ flex: 1 1 auto; min-height: 0; overflow-y: auto; display: flex; flex-direction: column; gap: 22px; }}
.fm-card-foot {{ display: flex; align-items: center; gap: 16px; border-top: 1px solid #EDEFEB; padding-top: 18px;
                margin-top: 22px; }}
.fm-drop {{ position: relative; height: 300px; flex-shrink: 0; }}
.fm-drop .q-uploader {{ width: 100%; height: 300px; max-height: none; border: 2px dashed #B9C2B8;
                       border-radius: 16px; box-shadow: none; background: #FAFBF9; }}
.fm-drop.loaded {{ height: 210px; }}
.fm-drop.loaded .q-uploader {{ height: 210px; border: 1.5px solid {GREEN}; }}
.fm-drop .q-uploader__header {{ display: none; }}
.fm-drop-text {{ position: absolute; inset: 0; display: flex; flex-direction: column; align-items: center;
                justify-content: center; gap: 12px; pointer-events: none; }}
.fm-drop-loaded {{ flex-direction: row; gap: 32px; }}
.fm-drop-title {{ font-size: 18px; font-weight: 700; }}
.fm-drop-sub {{ font-size: 14px; color: #5B635D; }}
.fm-link {{ color: {GREEN}; font-weight: 600; text-decoration: underline; cursor: pointer; pointer-events: auto; }}
.fm-thumb {{ width: 208px; height: 160px; border-radius: 10px; border: 1px solid #E3E6E1; background: #fff; }}
.fm-loaded-ok {{ font-size: 14px; font-weight: 600; color: {GREEN}; }}
.fm-loaded-name {{ font-size: 20px; font-weight: 700; margin-top: 6px; margin-bottom: 6px; }}
.fm-drop-busy {{ position: absolute; inset: 0; z-index: 5; display: flex; flex-direction: column; align-items: center;
                justify-content: center; gap: 10px; border-radius: 16px; background: rgba(250, 251, 249, .94); }}
.fm-busy-title {{ font-size: 16px; font-weight: 700; }}
.fm-drop-icon {{ width: 60px; height: 60px; border-radius: 16px; background: #E6F0E7; color: {GREEN};
                display: flex; align-items: center; justify-content: center; }}
.fm-form {{ width: 100%; display: grid; grid-template-columns: 1fr 1fr; column-gap: 20px; row-gap: 16px; }}
.fm-wide {{ grid-column: 1 / -1; }}
.fm-text .q-field__control {{ border-radius: 10px; }}
.fm-text .q-field__control:before {{ border-color: #D5DAD3; }}
.fm-input .q-field__control {{ min-height: 42px; height: 42px; border-radius: 10px; }}
.fm-input .q-field__control:before {{ border-color: #D5DAD3; }}
.fm-input .q-field__native {{ font-size: 14px; }}
.fm-seg {{ background: #EDEFEB; border-radius: 10px; padding: 4px; min-height: 42px; }}
.fm-seg .q-btn {{ min-height: 34px; border-radius: 8px; font-weight: 600; font-size: 13px; padding: 0 6px;
                 white-space: nowrap;
                 background: transparent !important; color: #3F4741 !important; }}
.fm-seg .q-btn[aria-pressed="true"] {{ background: #fff !important; color: #1B1F1C !important;
                                       box-shadow: 0 1px 2px rgba(0, 0, 0, .08); }}
.fm-last {{ display: flex; align-items: center; gap: 16px; padding: 16px; border: 1px solid #E3E6E1;
           border-radius: 14px; }}
.fm-last-icon {{ width: 48px; height: 48px; border-radius: 10px; background: #EEF3EE; color: {GREEN};
                display: flex; align-items: center; justify-content: center; flex-shrink: 0; }}
.fm-mapbox {{ position: relative; flex: 1 1 auto; min-height: 0; border-radius: 14px; overflow: hidden;
             border: 1px solid #E3E6E1; background: #628E48; }}
.fm-float {{ position: absolute; z-index: 1000; background: #fff; border-radius: 12px;
            box-shadow: 0 2px 8px rgba(0, 0, 0, .15); }}
.fm-tool {{ top: 16px; left: 16px; padding: 4px; display: flex; gap: 4px; align-items: center; }}
.fm-zoom {{ top: 16px; right: 16px; display: flex; flex-direction: column; overflow: hidden; }}
.fm-zoom .q-btn + .q-btn {{ border-top: 1px solid #E3E6E1; }}
.fm-mapbtn.q-btn {{ width: 44px; height: 44px; background: #fff; color: #1B1F1C; font-size: 20px; border-radius: 0; }}
.fm-legend {{ left: 12px; bottom: 12px; padding: 6px 10px; border-radius: 8px; display: flex; gap: 14px;
             font-size: 11px; }}
.fm-pill {{ position: absolute; z-index: 1000; left: 50%; bottom: 20px; transform: translateX(-50%);
           padding: 10px 16px; background: rgba(27, 31, 28, .88); color: #fff; border-radius: 999px;
           font-size: 13px; white-space: nowrap; }}
.fm-pill:empty {{ display: none; }}
.fm-poly {{ display: flex; align-items: center; gap: 10px; padding: 9px 10px; border-radius: 8px;
           font-size: 13px; cursor: pointer; }}
.fm-poly:hover {{ background: #F4F5F2; }}
.fm-poly.active {{ background: #E9F4F7; }}
.farm-vertex-handle {{ background: #2563eb; border: 2px solid white; border-radius: 50%; }}
.farm-insert-label {{ background: transparent; border: none; box-shadow: none; color: white; font-weight: bold;
                     font-size: 16px; }}
.leaflet-draw {{ display: none; }}
'''


def main():
    workspace = Path('workspace').resolve()
    workspace.mkdir(exist_ok=True)
    data_dir = Path('data').resolve()
    data_dir.mkdir(exist_ok=True)
    app.add_static_files('/local-previews', str(workspace))
    steps = STEPS

    @app.get('/tiles/{token}/{z}/{x}/{y}.png')
    def tile(token: str, z: int, x: int, y: int):
        try:
            content = render_tile(token, z, x, y)
        except KeyError:
            return Response(status_code=404)
        return Response(content, media_type='image/png', headers={'Cache-Control': 'max-age=86400'})

    @ui.page('/')
    def page():
        state = {'project': None, 'layers': [], 'vertices': [], 'proposals': None, 'proposal_layers': [],
                 'picked': set(), 'step': 'open', 'tool': 'navigate', 'bounds': None, 'fitted': False,
                 'output': None}
        vertex_event = 'farm-vertex-' + str(uuid4())
        selection_event = 'farm-selection-' + str(uuid4())
        proposal_event = 'farm-proposal-' + str(uuid4())
        insert_event = 'farm-insert-' + str(uuid4())
        remove_event = 'farm-remove-' + str(uuid4())
        ui.add_css(CSS)
        ui.page_title('Farm Mapping')

        def button(text, on_click=None, kind='secondary'):
            return ui.button(text, on_click=on_click, color=None).props('unelevated no-caps').classes(f'fm-btn fm-{kind}')

        def guard(action):
            try:
                action()
            except Exception as exc:
                ui.notify(str(exc), type='negative')

        def project():
            if state['project'] is None:
                raise ValueError('Please open a map first.')
            return state['project']

        # ---------- header ----------
        with ui.element('div').classes('fm-top'):
            with ui.element('div').classes('fm-logo'):
                ui.icon('map', size='20px')
            ui.label('Farm Mapping').classes('fm-title')
            chip = ui.label('No project open').classes('fm-chip')
            ui.element('div').classes('grow')
            undo_button = button('↶ Undo', lambda: guard(lambda: history('undo')))
            redo_button = button('↷ Redo', lambda: guard(lambda: history('redo')))
            button('Save project', lambda: guard(save), 'primary')

        # ---------- body ----------
        with ui.element('div').classes('fm-body') as body:
            side = ui.element('div').classes('fm-side')
            main_area = ui.element('div').classes('fm-main')

        with side:
            steps_card = ui.element('div').classes('fm-card fm-steps')
            side_panels = {key: ui.column().classes('w-full gap-3') for key in steps}

        # ----- step 1: open map (upload + flight details) -----
        contents = {}
        with main_area:
            with ui.element('div').classes('fm-card fm-open') as card:
                contents['open'] = card
                with ui.element('div').classes('fm-open-body'):
                    with ui.column().classes('gap-1'):
                        ui.label('Open map').classes('fm-h1')
                        open_subtitle = ui.label('Upload an orthomosaic (GeoTIFF) or continue your last project.') \
                            .classes('fm-muted')
                    with ui.element('div').classes('fm-drop w-full') as drop_box:
                        uploader = ui.upload(auto_upload=True, on_upload=lambda e: uploaded(e)).props(
                            'accept=".tif,.tiff,.json" flat')
                        with ui.element('div').classes('fm-drop-text') as drop_empty:
                            with ui.element('div').classes('fm-drop-icon'):
                                ui.icon('upload', size='28px')
                            ui.label('Drag a file here').classes('fm-drop-title')
                            with ui.row().classes('items-center gap-1 fm-drop-sub'):
                                ui.label('or')
                                ui.label('choose a file').classes('fm-link').on(
                                    'click', lambda: uploader.run_method('pickFiles'))
                                ui.label('· .tif, .tiff or .project.json')
                        # Shown once a map is open; dropping another file onto the box still replaces it.
                        with ui.element('div').classes('fm-drop-text fm-drop-loaded') as drop_loaded:
                            drop_thumb = ui.image().props('fit=cover').classes('fm-thumb')
                            with ui.column().classes('gap-0'):
                                ui.label('✓ Map loaded').classes('fm-loaded-ok')
                                drop_name = ui.label().classes('fm-loaded-name')
                                drop_details = ui.label().classes('fm-muted')
                                drop_project = ui.label().classes('fm-muted').style('margin-top: 8px')
                                button('Choose another file', lambda: uploader.run_method('pickFiles')).style(
                                    'pointer-events: auto; margin-top: 22px')
                        drop_loaded.set_visibility(False)
                        # Loading overlay while a file is uploaded and opened (large GeoTIFFs take seconds).
                        with ui.element('div').classes('fm-drop-busy') as drop_busy:
                            ui.spinner(size='42px', color='green-9', thickness=4)
                            busy_title = ui.label().classes('fm-busy-title')
                            busy_detail = ui.label().classes('fm-muted')
                        drop_busy.set_visibility(False)
                        uploader.on('start', lambda: show_busy('Uploading file…',
                                                               'Large drone images can take a few seconds.'))
                    flight_inputs = {}
                    with ui.column().classes('w-full gap-0') as flight_box:
                        ui.label('Flight details').classes('fm-h2').style('margin-bottom: 14px')
                        with ui.element('div').classes('fm-form'):
                            for name in FLIGHT_BASIC:
                                with ui.column().classes('gap-0'):
                                    ui.html(f'<span class="fm-label">{FLIGHT_LABELS[name]}'
                                            + (' <b>*</b>' if name in FLIGHT_REQUIRED else '') + '</span>',
                                            sanitize=False).style('margin-bottom: 6px')
                                    if name == 'drone_class':
                                        element = ui.toggle({'rtk': 'RTK', 'consumer': 'Consumer'}).props(
                                            'spread no-caps unelevated toggle-color=white toggle-text-color=black '
                                            'color=grey-3 text-color=grey-8').classes('fm-seg w-full')
                                    elif name == 'flight_date':
                                        # Date picker; the value stays an ISO string (YYYY-MM-DD).
                                        with ui.input(placeholder='Select a date').props('outlined dense').classes(
                                                'w-full fm-input') as element:
                                            with ui.menu().props('no-parent-event') as date_menu:
                                                ui.date(mask='YYYY-MM-DD').props(
                                                    'minimal color=green-9 '
                                                    f':options="d => d <= \'{date.today():%Y/%m/%d}\'"'
                                                ).bind_value(element).on_value_change(lambda: date_menu.close())
                                            with element.add_slot('append'):
                                                ui.icon('event').classes('cursor-pointer text-grey-7').on(
                                                    'click', date_menu.open)
                                        element.on('click', date_menu.open)
                                    elif name == 'flight_altitude_m':
                                        element = ui.number(min=0, format='%.6g').props('outlined dense').classes(
                                            'w-full fm-input')
                                    else:
                                        element = ui.input(placeholder=FLIGHT_PLACEHOLDERS.get(name, '')).props(
                                            'outlined dense').classes('w-full fm-input')
                                    element.on_value_change(lambda: flight_changed())
                                    flight_inputs[name] = element
                            with ui.column().classes('gap-0 fm-wide'):
                                ui.html('<span class="fm-label">Description</span>', sanitize=False).style(
                                    'margin-bottom: 6px')
                                description_input = ui.textarea(
                                    placeholder='e.g. North field after mowing, orchard rows in the east').props(
                                    'outlined dense autogrow').classes('w-full fm-text')
                                description_input.on_value_change(lambda: flight_changed())
                            with ui.column().classes('gap-0 fm-wide'):
                                ui.html('<span class="fm-label">Tags</span>', sanitize=False).style(
                                    'margin-bottom: 6px')
                                tags_input = ui.input_chips(new_value_mode='add-unique').props(
                                    'outlined dense placeholder="Type a tag and press Enter"').classes(
                                    'w-full fm-text')
                                tags_input.on_value_change(lambda: flight_changed())
                                ui.label('e.g. customer, crop, season – used to find maps later').classes(
                                    'fm-sub').style('margin-top: 6px')
                    flight_box.set_visibility(False)
                    with ui.column().classes('w-full gap-0') as last_project_section:
                        ui.label('Last opened project').classes('fm-h2').style('margin-bottom: 14px')
                        last_project_box = ui.element('div').classes('w-full')
                    # Not part of the design: a typed path for tests and demos without the file dialog.
                    with ui.expansion('Advanced: open a local file path').classes('w-full fm-muted') as advanced:
                        path = ui.input('Local GeoTIFF or project JSON path').props('outlined dense').classes('w-full')
                        with ui.row():
                            button('Open GeoTIFF', lambda: open_file(path.value, kind='raster'))
                            button('Open project', lambda: open_file(path.value, kind='project'))
                    advanced.set_visibility(os.environ.get('FARM_DEV') == '1')
                with ui.element('div').classes('fm-card-foot'):
                    open_status = ui.label().classes('fm-muted grow')
                    open_next = button('Next', lambda: guard(next_step), 'primary').classes('fm-big')

        # ----- map (step 2) -----
        with main_area:
            with ui.element('div').classes('fm-mapbox w-full') as map_box:
                m = ui.leaflet(options={'maxZoom': MAX_ZOOM, 'minZoom': 0, 'zoomControl': False}, draw_control={
                    'draw': {'polygon': True, 'rectangle': False, 'marker': False, 'circle': False,
                             'polyline': False, 'circlemarker': False},
                    'edit': {'edit': False, 'remove': False}}, hide_drawn_items=True).classes('w-full h-full')
                m.clear_layers()  # remove default online OpenStreetMap tiles
                with ui.element('div').classes('fm-float fm-tool') as toolbar:
                    button('+ Draw polygon', lambda: guard(start_drawing), 'draw')
                    analyze_button = button('Detect areas', kind='detect')
                    detection_spinner = ui.spinner(color='cyan-9').style('margin: 0 8px')
                detection_spinner.set_visibility(False)
                with ui.element('div').classes('fm-float fm-zoom'):
                    ui.button('+', on_click=lambda: m.run_map_method('zoomIn'), color=None).props(
                        'flat unelevated aria-label="Zoom in"').classes('fm-mapbtn')
                    ui.button('−', on_click=lambda: m.run_map_method('zoomOut'), color=None).props(
                        'flat unelevated aria-label="Zoom out"').classes('fm-mapbtn')
                hint = ui.label().classes('fm-pill')
                with ui.element('div').classes('fm-float fm-legend') as legend:
                    for color, fill, text in ((AREA_COLORS['work_area'], 'rgba(34,197,94,.25)', 'Work area'),
                                              (AREA_COLORS['navigable_area'], 'rgba(249,115,22,.25)', 'Drivable area'),
                                              (AREA_COLORS['obstacle'], 'rgba(180,35,24,.6)', 'Obstacle')):
                        with ui.row().classes('items-center no-wrap').style('gap: 6px'):
                            ui.element('span').style(f'width:14px;height:10px;background:{fill};'
                                                     f'border:2px solid {color};border-radius:2px')
                            ui.label(text)
        # ----- step 2: draw & check areas -----
        with side_panels['areas']:
            # Automatic suggestions (Tobias's detection): only shown once "Detect areas" was used.
            # Each suggestion can be picked on the map and accepted or rejected on its own.
            with ui.element('div').classes('fm-card w-full fm-panel') as detect_card:
                ui.label('Suggestions').classes('fm-h2')
                detection_status = ui.label('No analysis started yet.').classes('fm-sub')
                picked_label = ui.label().classes('fm-muted')
                with ui.row().classes('w-full no-wrap gap-2'):
                    accept_button = button('Accept', lambda: guard(accept_picked), 'primary').classes(
                        'grow')
                    reject_button = button('Reject', lambda: guard(reject_picked)).classes('grow')
                with ui.row().classes('w-full no-wrap gap-2'):
                    accept_all_button = button('Accept all', lambda: guard(accept_all)).classes('grow')
                    discard_button = button('Reject all', lambda: guard(clear_detection)).classes('grow')
                proposal_buttons = (accept_button, reject_button, accept_all_button, discard_button)
                for b in proposal_buttons:
                    b.disable()
            detect_card.set_visibility(False)
            with ui.element('div').classes('fm-card w-full fm-panel fm-editor'):
                inspector_title = ui.label('No polygon selected').classes('fm-h2')
                selected = ui.select({}, label='Polygon')
                selected.set_visibility(False)
                with ui.column().classes('w-full gap-0'):
                    ui.label('Category').classes('fm-label').style('margin-bottom: 8px')
                    category = ui.toggle(CATEGORY_LABELS, value='work_area').props(
                        'spread no-caps unelevated toggle-color=white toggle-text-color=black color=grey-3 '
                        'text-color=grey-8').classes('fm-seg w-full')
                with ui.column().classes('w-full gap-0'):
                    ui.label('Subcategory').classes('fm-label').style('margin-bottom: 8px')
                    subtype = ui.input(value='field').props('outlined dense').classes('w-full fm-input')
                with ui.column().classes('w-full gap-0'):
                    ui.label('Note').classes('fm-label').style('margin-bottom: 8px')
                    notes = ui.input(placeholder='optional').props('outlined dense').classes('w-full fm-input')
                review_hint = ui.label().classes('text-amber-800 text-sm')
                with ui.row().classes('w-full items-center justify-between no-wrap'):
                    ui.label('Move corners').classes('text-sm').tooltip(
                        'Drag to move · Right-click a corner to remove · Undo to restore')
                    edit_vertices = ui.switch(value=False, on_change=lambda: guard(render_vertices)).props(
                        'color=cyan-9 dense')
                button('Simplify outline', lambda: guard(simplify_outline)).classes('w-full')
                with ui.row().classes('w-full no-wrap gap-2'):
                    button('Apply', lambda: guard(update), 'primary').classes('grow')
                    button('Delete', lambda: guard(delete), 'danger').classes('grow')
            with ui.element('div').classes('fm-card w-full fm-panel'):
                ui.label('Polygons and areas').classes('fm-h2')
                polygon_list = ui.column().classes('w-full gap-1')

        # ---------- footer (map steps; step 1 has its footer inside the card) ----------
        with ui.element('div').classes('fm-foot') as footer:
            button('Back', lambda: go(-1)).classes('fm-big')
            footer_status = ui.label().classes('grow text-center fm-muted')
            next_button = button('Next', lambda: guard(next_step), 'primary').classes('fm-big')

        # ---------- navigation ----------
        def step_done(key):
            p = state['project']
            if p is None:
                return False
            if key == 'open':
                return not flight_missing()
            return bool(p.features)

        def step_subtitle(key):
            p = state['project']
            if key == 'open':
                if p is None:
                    return 'choose a GeoTIFF or project'
                gsd = p.raster.get('gsd_m')
                return Path(p.raster_path).name + (f' · {gsd[0] * 100:.1f} cm/px' if gsd else '')
            if p is None:
                return ''
            return f'{len(p.features)} polygons'

        def render_steps():
            steps_card.clear()
            current = steps.index(state['step'])
            with steps_card:
                for index, key in enumerate(steps):
                    active = key == state['step']
                    done = step_done(key) and not active
                    row = ui.element('div').classes('fm-step' + (' active' if active else '')).mark(f'step-{key}')
                    row.on('click', partial(guard, partial(jump, key)))
                    with row:
                        ui.label('✓' if done else str(index + 1)).classes(
                            'fm-dot ' + ('now' if active else 'done' if done else 'todo'))
                        with ui.column().classes('gap-0'):
                            ui.label(STEP_TITLES[key])
                            subtitle = step_subtitle(key)
                            if subtitle and (active or index < current or done):
                                ui.label(subtitle).classes('fm-sub').style('font-weight: 400')

        def jump(key):
            if key != 'open' and state['project'] is None:
                ui.notify('Open a map first.', type='warning')
                return
            if state['step'] == 'open' and state['project'] is not None and not flight_missing():
                apply_flight()
            show_step(key)

        def go(offset):
            index = steps.index(state['step']) + offset
            if 0 <= index < len(steps):
                jump(steps[index])

        def next_step():
            key = state['step']
            if key == 'open':
                apply_flight()
            if key == steps[-1]:
                export_map()
                return
            go(1)

        def show_step(key):
            state['step'] = key
            for name, panel in side_panels.items():
                panel.set_visibility(name == key)
            for name, content in contents.items():
                content.set_visibility(name == key)
            on_map = key == 'areas'
            map_box.set_visibility(on_map)
            footer.set_visibility(on_map)
            body.classes(remove='nofoot') if on_map else body.classes(add='nofoot')
            side.classes(add='narrow') if on_map else side.classes(remove='narrow')
            for element in (undo_button, redo_button, toolbar, legend):
                element.set_visibility(on_map)
            if on_map:
                # Leaflet must measure its container again after being hidden. Called directly: a ui.timer
                # created here would live in the step list, which update_chrome() rebuilds, and never fire.
                # The JavaScript itself waits until the container has a size.
                map_shown()
            update_chrome()

        def update_chrome():
            p = state['project']
            if p is None:
                chip.set_text('No project open')
            else:
                chip.set_text(Path(p.raster_path).name)
            render_steps()
            update_footer()
            update_hint()
            render_last_project()

        def update_footer():
            key = state['step']
            index = steps.index(key)
            p = state['project']
            prefix = f'Step {index + 1} of {len(steps)}'
            if key == 'open':
                missing = flight_missing() if p else []
                open_status.set_text(prefix if p is None else prefix + (
                    f' · fill in {" and ".join(FLIGHT_LABELS[n] for n in missing)} to continue' if missing
                    else f' · {Path(p.raster_path).name} loaded'))
                open_next.set_enabled(p is not None and not missing)
                return
            footer_status.set_text(prefix)
            next_button.set_text('Export GeoJSON' if key == steps[-1] else 'Next')
            next_button.set_enabled(p is not None)

        def mark_changed():
            update_chrome()

        # ---------- map tools ----------
        def start_drawing():
            project()
            state['tool'] = 'draw'
            ui.run_javascript(f'getElement({m.id}).map.getContainer()'
                              '.querySelector(".leaflet-draw-draw-polygon").click()')
            update_hint()

        def map_shown():
            # Wait in the browser until the container really has a size, then re-measure (and fit once:
            # the map was hidden while the field was loaded, so the first fit saw a 0×0 map).
            fit = f'm.fitBounds({json.dumps(state["bounds"])});' if state['bounds'] and not state['fitted'] else ''
            state['fitted'] = state['fitted'] or bool(fit)
            ui.run_javascript(f'''const m = getElement({m.id}).map;
                const ready = () => {{
                    if (!m.getContainer().clientWidth) return setTimeout(ready, 50);
                    m.invalidateSize(); {fit}
                }};
                ready();''')

        def update_hint():
            p = state['project']
            if p is None or state['step'] != 'areas':
                text = ''
            elif state['tool'] == 'draw':
                text = 'Click to place corners · click the first corner to finish'
            else:
                text = 'Drag to move · Right-click a corner to remove · Blue midpoint adds a corner' if edit_vertices.value and selected.value else ''
            hint.set_text(text)

        # ---------- open files ----------
        def render_last_project():
            last_project_box.clear()
            try:
                last = app.storage.general.get('last_project')
            except Exception:  # storage not available, e.g. in tests
                last = None
            with last_project_box:
                if not last:
                    ui.label('No saved project yet. Upload a map to start.').classes('fm-muted')
                    return
                with ui.element('div').classes('fm-last w-full'):
                    with ui.element('div').classes('fm-last-icon'):
                        ui.icon('map', size='22px')
                    with ui.column().classes('gap-0 grow'):
                        ui.label(Path(last['path']).name).style('font-size: 15px; font-weight: 700')
                        ui.label(last.get('summary', '')).classes('fm-sub')
                    button('Continue project', lambda: open_file(last['path']))

        def remember_project():
            p = state['project']
            summary = [p.flight.get('map_id', p.name) if p.flight else p.name, f'{len(p.features)} polygons',
                       f'saved {datetime.now():%d.%m.%Y %H:%M}']
            try:
                app.storage.general['last_project'] = {'path': state['output'], 'summary': ' · '.join(summary)}
            except Exception:
                pass

        def show_busy(title, detail=''):
            busy_title.set_text(title)
            busy_detail.set_text(detail)
            drop_busy.set_visibility(True)

        def prepare(value, kind):
            """Slow file work (checksum, reading, preview). Runs in a background thread."""
            if kind == 'project':
                p = Project.load(value)
                # A project from another computer: look for its GeoTIFF among the uploads.
                uploaded_raster = data_dir / Path(p.raster_path).name
                if not Path(p.raster_path).is_file() and uploaded_raster.is_file():
                    p.raster_path = str(uploaded_raster)
                p.verify_raster()
                output = str(Path(value).expanduser().resolve())
            else:
                p = open_project(value)
                output = str(workspace / f'{p.name}.project.json')
            target = workspace / f'{uuid4()}.png'
            bounds = preview(p, target)
            ensure_raster_summary(p)
            return p, output, target, bounds

        async def open_file(value, kind=None):
            value = (value or '').strip()
            kind = kind or ('project' if Path(value).suffix.lower() == '.json' else 'raster')
            path.value = value
            show_busy('Opening map…', Path(value).name)
            try:
                p, output, target, bounds = await run.io_bound(prepare, value, kind)
                state['project'], state['output'] = p, output
                display(target, bounds, kind)
            except Exception as exc:
                ui.notify(str(exc), type='negative')
            finally:
                drop_busy.set_visibility(False)

        def unique_path(folder, name):
            target = folder / Path(name).name
            stem, suffix, index = target.stem, target.suffix, 1
            while target.exists():  # never overwrite an earlier upload
                target = target.with_name(f'{stem}-{index}{suffix}')
                index += 1
            return target

        async def uploaded(e):
            suffix = Path(e.file.name).suffix.lower()
            if suffix not in ('.tif', '.tiff', '.json'):
                ui.notify('Please upload a .tif/.tiff or .json file.', type='negative')
                return
            folder = workspace if suffix == '.json' else data_dir
            target = unique_path(folder, e.file.name)
            show_busy('Saving file…', e.file.name)
            try:
                await e.file.save(target)
                e.sender.reset()
                show_busy('Checking file…', e.file.name)
                duplicate = await run.io_bound(find_duplicate, folder, target, Path(e.file.name).name)
            except Exception as exc:
                drop_busy.set_visibility(False)
                ui.notify(str(exc), type='negative')
                return
            if duplicate:  # identical file already uploaded: open that one instead of keeping a copy
                target.unlink()
                target = duplicate
                ui.notify(f'File already uploaded: {target.name}', type='info')
            else:
                ui.notify(f'{target.name} uploaded.', type='positive')
            await open_file(str(target))

        def find_duplicate(folder, target, name):
            digest = file_hash(target)
            same_name_first = lambda file: (file.name != name, file.name)
            return next((file for file in sorted(folder.glob('*' + target.suffix), key=same_name_first)
                         if file != target and file.stat().st_size == target.stat().st_size
                         and file_hash(file) == digest), None)

        def save():
            project().save(state['output'])
            remember_project()
            update_chrome()
            ui.notify(f'Saved: {Path(state["output"]).name}', type='positive')

        def display(target, bounds, kind):
            p = project()
            clear_detection()
            metadata = p.raster
            resolution = metadata.get('gsd_m')
            area = metadata.get('image_area_ha')
            drop_thumb.set_source('/local-previews/' + target.name)
            drop_name.set_text(Path(p.raster_path).name)
            drop_details.set_text(' · '.join(filter(None, (
                f'{resolution[0] * 100:.1f} cm/pixel' if resolution else None,
                f'{area:.2f} ha' if area is not None else None,
                f"{metadata['width']} × {metadata['height']} pixels"))))
            drop_project.set_text(f"Project: {Path(state['output']).name}" if kind == 'project'
                                  else 'New project – saved as ' + Path(state['output']).name)
            drop_empty.set_visibility(False)
            drop_loaded.set_visibility(True)
            drop_box.classes(add='loaded')
            m.clear_layers()
            state.update(layers=[], vertices=[], bounds=bounds, fitted=state['step'] == 'areas')
            selected.value = None
            # Preview below the tiles: Leaflet stacks tile layers above images in the same pane.
            m.image_overlay(url='/local-previews/' + target.name, bounds=bounds, options={'pane': 'tilePane'})
            token, min_zoom, max_native_zoom = register(p.raster_path, p.raster['sha256'])
            m.tile_layer(url_template=f'/tiles/{token}/{{z}}/{{x}}/{{y}}.png',
                         options={'minZoom': min_zoom, 'maxNativeZoom': max_native_zoom, 'maxZoom': MAX_ZOOM})
            fill_flight_form(p)
            m.run_map_method('fitBounds', bounds)
            refresh()

        # ---------- flight details (part of step 1) ----------
        def flight_values():
            return {name: element.value for name, element in flight_inputs.items()}

        def flight_missing():
            values = flight_values()
            return [name for name in FLIGHT_REQUIRED if values.get(name) is None or str(values[name]).strip() == '']

        def flight_changed():
            if state['project'] is not None:
                update_footer()
                render_steps()

        def fill_flight_form(p):
            for name, element in flight_inputs.items():
                element.value = p.flight.get(name)
            description_input.value = p.description
            tags_input.value = list(p.tags)
            flight_box.set_visibility(True)
            last_project_section.set_visibility(False)
            open_subtitle.set_text('Map loaded. Add a few details about the flight.')
            flight_changed()

        def apply_flight():
            """Store the basic flight details; the map ID is derived from field, drone class and altitude."""
            p = project()
            values = flight_values()
            missing = flight_missing()
            if missing:
                raise ValueError(f'Please fill in {" and ".join(FLIGHT_LABELS[n] for n in missing)}.')
            try:
                flight_date = date.fromisoformat(str(values['flight_date']).strip()).isoformat()
            except ValueError:
                raise ValueError('Flight date must be in the format YYYY-MM-DD.') from None
            farm = str(values['farm']).strip()
            altitude = values.get('flight_altitude_m')
            model = (values.get('drone_model') or '').strip() or None
            drone_class = values.get('drone_class') or None
            map_id = p.flight.get('map_id') if p.flight.get('farm') == farm else None
            map_id = map_id or '-'.join(filter(None, (farm, drone_class.upper() if drone_class else None,
                                                      f'{altitude:g}m' if altitude is not None else None,
                                                      flight_date)))
            flight = dict(p.flight)
            flight.update(map_id=map_id, farm=farm, flight_date=flight_date, drone_model=model,
                          drone_class=drone_class, flight_altitude_m=altitude)
            description = (description_input.value or '').strip()
            tags = list(dict.fromkeys(t.strip() for t in tags_input.value or [] if t.strip()))
            if flight != p.flight or description != p.description or tags != p.tags:
                p.flight, p.description, p.tags = flight, description, tags
                mark_changed()

        # ---------- polygons ----------
        def render_polygon_list():
            features = project().features
            polygon_list.clear()
            with polygon_list:
                if not features:
                    ui.label('No polygons yet. Use + Draw polygon or Detect areas on the map.').classes('fm-muted')
                    return
                for category_key, (label, color) in GROUP_LABELS.items():
                    members = [(index, feature) for index, feature in enumerate(features, 1)
                               if feature['properties']['category'] == category_key]
                    with ui.row().classes('items-center gap-2 q-mt-sm'):
                        ui.badge(str(len(members))).style(f'background:{color}')
                        ui.label(label).classes('text-sm font-semibold')
                    for index, feature in members:
                        props = feature['properties']
                        row = ui.element('div').classes('fm-poly' + (' active' if feature['id'] == selected.value
                                                                     else ''))
                        row.on('click', partial(selected.set_value, feature['id']))
                        with row:
                            ui.element('span').style(f'width:4px;height:20px;background:{color};border-radius:2px')
                            ui.label(f"{props.get('name') or f'Polygon {index}'} · {props['subcategory']}")
                            ui.element('div').classes('grow')
                            ui.label('Review needed' if props.get('review_flag') else
                                     TRAVERSAL_LABELS[props['traversability']]).classes(
                                'fm-sub' + (' text-amber-800' if props.get('review_flag') else ''))

        def refresh():
            p = project()
            for layer in state['layers']:
                m.remove_layer(layer)
            state['layers'] = []
            colors = AREA_COLORS
            for f in p.geojson()['features']:
                props = f['properties']
                color = props.get('structure_color', colors['work_area']) if props['category'] == 'work_area' \
                    else colors[props['category']]
                layer = m.generic_layer(name='geoJSON', args=[f, {'style': {
                    'color': color, 'fillColor': color, 'weight': 3 if f['id'] == selected.value else 2,
                    'fillOpacity': 0.5 if props['category'] == 'obstacle' else 0.15}}])
                state['layers'].append(layer)
                layer.run_method(':on', json.dumps('click'),
                                 f'e => emitEvent({json.dumps(selection_event)}, {json.dumps(f["id"])})')
            selected.set_options({f['id']: f"{f['properties']['subcategory']} · {f['id'][:8]}" for f in p.features},
                                 value=selected.value if any(f['id'] == selected.value for f in p.features) else None)
            render_polygon_list()
            render_vertices()
            mark_changed()

        def choose(e):
            p = project()
            f = next((f for f in p.features if f['id'] == e.value), None)
            if f:
                index = p.features.index(f) + 1
                props = f['properties']
                inspector_title.set_text(props.get('name') or f'Polygon {index}')
                category.value, subtype.value = props['category'], props['subcategory']
                notes.value = props.get('notes', '')
                review_hint.set_text(props.get('review_reason', '') if props.get('review_flag') else '')
            else:
                inspector_title.set_text('No polygon selected')
            render_polygon_list()
            render_vertices()
            update_hint()
        selected.on_value_change(lambda e: guard(lambda: choose(e)))

        def render_vertices():
            for marker in state['vertices']:
                if marker in m.layers:
                    m.remove_layer(marker)
            state['vertices'] = []
            if not edit_vertices.value or state['project'] is None:
                update_hint()
                return
            p = project()
            feature = next((f for f in p.features if f['id'] == selected.value), None)
            if feature is None:
                return
            for part, ring, index, coordinate in vertex_positions(feature, p.raster['crs']):
                marker = m.marker(latlng=(coordinate[1], coordinate[0]), options={'draggable': True})
                marker.run_method(':setIcon',
                                  "L.divIcon({className:'farm-vertex-handle',html:'',iconSize:[10,10],iconAnchor:[5,5]})")
                state['vertices'].append(marker)
                payload = json.dumps({'id': feature['id'], 'part': part, 'ring': ring,
                                      'index': index, 'revision': p.revision})
                marker.run_method('bindTooltip',
                                  'Drag to move · Right-click to remove' +
                                  (' · The last three corners remove the hole' if ring > 0 else ''))
                marker.run_method(':on', json.dumps('contextmenu'),
                                  f'e => {{L.DomEvent.stop(e.originalEvent); '
                                  f'emitEvent({json.dumps(remove_event)}, {payload});}}')
                marker.run_method(':on', json.dumps('dragend'),
                                  f'e => {{const p=e.target.getLatLng(); '
                                  f'emitEvent({json.dumps(vertex_event)}, '
                                  f'{{...{payload}, lng:p.lng, lat:p.lat}});}}')
            for part, ring, index, coordinate in edge_midpoints(feature, p.raster['crs']):
                marker = m.generic_layer(name='circleMarker', args=[
                    [coordinate[1], coordinate[0]],
                    {'radius': 9, 'color': '#ffffff', 'weight': 2,
                     'fillColor': '#2563eb', 'fillOpacity': 1, 'bubblingMouseEvents': False}])
                state['vertices'].append(marker)
                marker.run_method('bindTooltip', 'Add corner', {'direction': 'top'})
                payload = json.dumps({'id': feature['id'], 'part': part, 'ring': ring,
                                      'index': index, 'revision': p.revision})
                marker.run_method(':on', json.dumps('click'),
                                  f'e => emitEvent({json.dumps(insert_event)}, {payload})')
            update_hint()

        def vertex_removed(e):
            try:
                p = project()
                data = e.args
                if data['revision'] != p.revision:
                    raise ValueError('The map has changed. Please select the corner again.')
                remove_vertex(p, data['id'], data['part'], data['ring'], data['index'])
                refresh()
            finally:
                render_vertices()
        ui.on(remove_event, lambda e: guard(lambda: vertex_removed(e)))

        def vertex_inserted(e):
            try:
                p = project()
                data = e.args
                if data['revision'] != p.revision:
                    raise ValueError('The map has changed. Please select the edge again.')
                insert_vertex(p, data['id'], data['part'], data['ring'], data['index'])
                refresh()
            finally:
                render_vertices()
        ui.on(insert_event, lambda e: guard(lambda: vertex_inserted(e)))

        def vertex_dragged(e):
            try:
                p = project()
                data = e.args
                if data['revision'] != p.revision:
                    raise ValueError('The map has changed. Please move the corner again.')
                move_vertex(p, data['id'], data['part'], data['ring'], data['index'], data['lng'], data['lat'])
                refresh()
            finally:
                render_vertices()
        ui.on(vertex_event, lambda e: guard(lambda: vertex_dragged(e)))
        ui.on(selection_event, lambda e: selected.set_value(e.args))

        def drawn(e):
            p = project()
            points = e.args['layer']['_latlngs']
            while isinstance(points[0], list):
                points = points[0]
            geom = Polygon([(v['lng'], v['lat']) for v in points])
            feature = make_feature(project_geometry(geom, 'EPSG:4326', p.raster['crs']), category.value,
                                   subtype.value.strip() or 'field',
                                   traversability=TRAVERSAL_BY_CATEGORY[category.value])
            p.edit(p.features + [feature])
            state['tool'] = 'navigate'
            refresh()
            selected.value = feature['id']
        m.on('draw:created', lambda e: guard(lambda: drawn(e)))

        def simplify_outline():
            p = project()
            if not selected.value:
                raise ValueError('Please select a polygon.')
            identifier = selected.value
            target = next(f for f in p.features if f['id'] == identifier)
            before, after, tolerance = simplify_project_outline(p, identifier, _footprint(p, target))
            if after == before:
                ui.notify('No further reduction is possible within the default limits.')
                return
            refresh()
            selected.set_value(identifier)
            ui.notify(f'Outline simplified: {before} → {after} corners ({tolerance:g} m). '
                      'Click again for a stronger simplification, or Undo to revert.')

        def update():
            p = project()
            if not selected.value:
                raise ValueError('Please select a polygon.')
            features = deepcopy(p.features)
            f = next(f for f in features if f['id'] == selected.value)
            f['properties'].update(category=category.value, subcategory=subtype.value.strip(),
                                   traversability=TRAVERSAL_BY_CATEGORY[category.value], notes=notes.value,
                                   review_status='manually_edited')
            p.edit(features)
            refresh()

        def delete():
            p = project()
            if not selected.value:
                raise ValueError('Please select a polygon.')
            p.edit([f for f in p.features if f['id'] != selected.value])
            selected.value = None
            refresh()

        def history(direction):
            getattr(project(), direction)()
            refresh()

        # ---------- automatic suggestions ----------
        def remove_proposal_layers():
            for layer in state['proposal_layers']:
                if layer in m.layers:
                    m.remove_layer(layer)
            state['proposal_layers'] = []

        def clear_detection(message='No pending suggestions.'):
            remove_proposal_layers()
            state.update(proposals=None, picked=set())
            picked_label.set_text('')
            for b in proposal_buttons:
                b.disable()
            detection_status.set_text(message)

        def render_proposals():
            """Draw the pending suggestions; picked ones are highlighted. Clicking one toggles it."""
            remove_proposal_layers()
            result, p = state['proposals'], project()
            displayed = [{**feature, 'geometry': mapping(project_geometry(
                shape(feature['geometry']), p.raster['crs'], 'EPSG:4326'))} for feature in result.features]
            groups = {}
            for f in displayed:
                key = 'picked' if f['id'] in state['picked'] else f['properties'].get('structure_color', 'plain')
                groups.setdefault(key, []).append(f)
            for key, features in sorted(groups.items(), key=lambda item: item[0] == 'picked'):
                if key == 'picked':
                    style = {'color': '#FACC15', 'fillColor': '#FACC15', 'fillOpacity': 0.35, 'weight': 3}
                elif key == 'plain':
                    style = {'color': '#0891b2', 'fillOpacity': 0.12, 'dashArray': '6 6', 'weight': 2}
                else:
                    style = {'color': key, 'fillColor': key, 'fillOpacity': 0.22, 'weight': 2}
                layer = m.generic_layer(name='geoJSON', args=[
                    {'type': 'FeatureCollection', 'features': features}, {'style': style}])
                layer.run_method(':on', json.dumps('click'),
                                 f'e => emitEvent({json.dumps(proposal_event)}, e.layer.feature.id)')
                state['proposal_layers'].append(layer)
            count, total = len(state['picked']), len(result.features)
            picked_label.set_text(f'{count} of {total} selected' if count else
                                  f'{total} pending · click suggestions on the map to select them')
            for b in (accept_button, reject_button):
                b.set_enabled(bool(count))
            for b in (accept_all_button, discard_button):
                b.enable()

        def toggle_pick(identifier):
            if state['proposals'] is None or state['step'] != 'areas':
                return
            state['picked'] ^= {identifier}
            render_proposals()

        def drop_pending(ids, message):
            result = state['proposals']
            result.features = [f for f in result.features if f['id'] not in ids]
            state['picked'] -= ids
            if result.features:
                render_proposals()
                detection_status.set_text(message)
            else:
                clear_detection(message)

        def accept_ids(ids):
            p = project()
            count = accept_proposals(p, state['proposals'], ids)
            drop_pending(ids, f'{count} suggestions added. Check them and save the project; Undo takes them back.')
            refresh()

        def accept_picked():
            accept_ids(set(state['picked']))

        def accept_all():
            accept_ids({f['id'] for f in state['proposals'].features})

        def reject_picked():
            ids = set(state['picked'])
            drop_pending(ids, f'{len(ids)} suggestions rejected.')

        async def analyze():
            analyze_button.disable()
            detection_spinner.set_visibility(True)
            try:
                p = project()
                clear_detection()
                detect_card.set_visibility(True)
                detection_status.set_text('Analysis running: reading raster, applying RGB rules, creating polygons …')
                result = await run.cpu_bound(ColorBaseline().detect, p.raster_path, p.raster['sha256'])
                if state['project'] is not p:
                    raise ValueError('Project changed during the analysis. Please analyze again.')
                counts = {key: sum(f['properties']['category'] == key for f in result.features) for key in CATEGORIES}
                detection_status.set_text(
                    f"{len(result.features)} suggestions: {counts['work_area']} work areas, "
                    f"{counts['navigable_area']} path candidates, {counts['obstacle']} obstacle candidates; "
                    f"{result.metadata['orchard_candidate_count']} possible orchards, "
                    f"{result.metadata.get('row_region_count', 0)} areas with planting rows, "
                    f"{result.metadata.get('structure_group_count', 0)} structure groups. "
                    f"{result.metadata['omitted_by_limit']} more left out by the polygon limit. "
                    'Click suggestions on the map to select them. Existing polygons take priority.')
                if result.features:
                    state.update(proposals=result, picked=set())
                    render_proposals()
            except Exception as exc:
                detection_status.set_text(f'Analysis failed: {exc}')
                ui.notify(str(exc), type='negative')
            finally:
                analyze_button.enable()
                detection_spinner.set_visibility(False)
        analyze_button.on('click', analyze)
        ui.on(proposal_event, lambda e: toggle_pick(e.args))

        # ---------- approve & export ----------
        def export_map():
            """Export GeoJSON = the user confirms the checked map.

            Only the original obstacle outlines are exported; safety distances depend on the robot."""
            p = project()
            if not p.approved:
                p.approve()
                refresh()
            data = p.geojson(final=True)
            name = (p.flight.get('map_id') or p.name) if p.flight else p.name
            ui.download(json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2).encode(), f'{name}.geojson')
            ui.notify(f'Exported: {name}.geojson', type='positive')

        show_step('open')
    # FARM_HOST=0.0.0.0 makes the app reachable from other machines on the network.
    ui.run(host=os.environ.get('FARM_HOST', '127.0.0.1'), port=int(os.environ.get('FARM_PORT', 8080)),
           title='Farm Mapping', reload=False)


if __name__ == '__main__':
    main()
