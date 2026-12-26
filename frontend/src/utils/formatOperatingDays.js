const weekdays = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
const shortWeekdays = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

function formatOperatingDays(days) {
  const openDays = days
    .map((day) => weekdays.indexOf(day))
    .filter((day) => day >= 0)
    .sort((first, second) => first - second);
  const ranges = [];

  for (let index = 0; index < openDays.length;) {
    let end = index;
    while (end + 1 < openDays.length && openDays[end + 1] === openDays[end] + 1) {
      end += 1;
    }
    ranges.push(
      end === index
        ? shortWeekdays[openDays[index]]
        : `${shortWeekdays[openDays[index]]}–${shortWeekdays[openDays[end]]}`,
    );
    index = end + 1;
  }

  return ranges.join(", ");
}

export { formatOperatingDays };
