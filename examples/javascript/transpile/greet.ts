type Trip = { place: string; nights: number };

const plan: Trip[] = [
  { place: "Kyoto", nights: 4 },
  { place: "Osaka", nights: 2 },
];

const nights = plan.reduce((total, trip) => total + trip.nights, 0);
console.log(nights);
