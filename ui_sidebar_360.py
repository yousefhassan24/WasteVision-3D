from ursina import Entity, Text, color, mouse, held_keys, time


class CollapsibleSidebarManager:
    """يدير طي وفتح اللوحات الثلاث في الجانب الأيمن ودوران السلة 360 درجة."""

    def __init__(self, station_entity):
        self.station = station_entity
        self.auto_spin = False
        self.states = {"cam": True, "ai": True, "iot": True}
        self.sections = {}

    def register_section(self, key, header_entities, body_entities, open_height, closed_height=0.048):
        self.sections[key] = {
            "headers": header_entities,
            "bodies": body_entities,
            "open_h": open_height,
            "closed_h": closed_height,
        }

    def toggle(self, key):
        self.states[key] = not self.states[key]
        self.relayout()

    def relayout(self):
        y_cursor = 0.455
        for key in ("cam", "ai", "iot"):
            if key not in self.sections:
                continue
            sec = self.sections[key]
            is_open = self.states[key]
            for hdr, offset_y in sec["headers"]:
                hdr.y = y_cursor + offset_y
            for body, offset_y in sec["bodies"]:
                body.enabled = is_open
                if is_open:
                    body.y = y_cursor + offset_y
            y_cursor -= sec["open_h"] if is_open else sec["closed_h"]

    def update_360_orbit(self):
        if self.auto_spin:
            self.station.rotation_y = (self.station.rotation_y + 28.0 * time.dt) % 360.0
        if mouse.right:
            self.station.rotation_y = (self.station.rotation_y - mouse.velocity[0] * 180.0) % 360.0
            self.station.rotation_x = max(-35.0, min(45.0, self.station.rotation_x + mouse.velocity[1] * 120.0))
        if held_keys["left arrow"]:
            self.station.rotation_y = (self.station.rotation_y + 90.0 * time.dt) % 360.0
        if held_keys["right arrow"]:
            self.station.rotation_y = (self.station.rotation_y - 90.0 * time.dt) % 360.0