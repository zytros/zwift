import xml.etree.ElementTree as ET
from typing import List
from src.workout.model import Workout, WorkoutSegment

class ZWOParser:
    @staticmethod
    def parse_file(filepath: str) -> Workout:
        tree = ET.parse(filepath)
        root = tree.getroot()

        name = root.findtext("name", "Custom Workout")
        author = root.findtext("author", "Zwift User")
        description = root.findtext("description", "")

        segments: List[WorkoutSegment] = []
        workout_elem = root.find("workout")
        if workout_el := workout_elem:
            for elem in workout_el:
                tag = elem.tag.lower()
                duration = int(float(elem.attrib.get("Duration", 60)))
                # ZWO power is typically fraction of FTP (e.g. Power="0.75" or PowerLow="0.7" PowerHigh="0.9")
                p_low = float(elem.attrib.get("Power", elem.attrib.get("PowerLow", 0.5)))
                p_high = float(elem.attrib.get("PowerHigh", p_low))
                cadence = elem.attrib.get("Cadence")
                cadence_val = int(cadence) if cadence else None
                text = elem.attrib.get("text", "")

                seg_name = tag.capitalize()
                if "warmup" in tag:
                    seg_name = "Warmup"
                elif "cooldown" in tag:
                    seg_name = "Cooldown"
                elif "ramp" in tag:
                    seg_name = "Ramp"
                elif "interval" in tag:
                    seg_name = "Interval"
                elif "steadystate" in tag or "steadyState" in elem.tag:
                    seg_name = "Steady State"

                segments.append(WorkoutSegment(
                    name=seg_name,
                    duration=duration,
                    power_low=p_low,
                    power_high=p_high,
                    cadence=cadence_val,
                    description=text
                ))

        return Workout(name=name, author=author, description=description, segments=segments)

    @staticmethod
    def export_to_zwo(workout: Workout, filepath: str):
        root = ET.Element("workout_file")
        ET.SubElement(root, "author").text = workout.author
        ET.SubElement(root, "name").text = workout.name
        ET.SubElement(root, "description").text = workout.description

        workout_elem = ET.SubElement(root, "workout")
        for seg in workout.segments:
            # ZWO element names are case-sensitive: Warmup, Cooldown, Ramp, SteadyState.
            name = seg.name.lower()
            is_ramp = seg.power_low != seg.power_high
            if is_ramp and "warmup" in name:
                tag_name = "Warmup"
            elif is_ramp and "cooldown" in name:
                tag_name = "Cooldown"
            elif is_ramp:
                tag_name = "Ramp"
            else:
                tag_name = "SteadyState"

            attribs = {"Duration": str(seg.duration)}
            if is_ramp:
                attribs["PowerLow"] = str(round(seg.power_low, 3))
                attribs["PowerHigh"] = str(round(seg.power_high, 3))
            else:
                attribs["Power"] = str(round(seg.power_low, 3))
            if seg.cadence:
                attribs["Cadence"] = str(seg.cadence)
            if seg.description:
                attribs["text"] = seg.description

            ET.SubElement(workout_elem, tag_name, attribs)

        tree = ET.ElementTree(root)
        tree.write(filepath, encoding="utf-8", xml_declaration=True)
